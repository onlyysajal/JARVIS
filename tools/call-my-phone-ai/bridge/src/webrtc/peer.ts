import {
  MediaStreamTrack,
  RTCIceCandidate,
  RTCPeerConnection,
  RtpHeader,
  RtpPacket,
  useOPUS,
} from "werift";
import { OpusPacer } from "./opus-pacer.js";

export interface WebRtcCallbacks {
  onIceCandidate: (candidate: { candidate: string; sdpMid: string | null; sdpMLineIndex: number | null }) => void;
  onConnected: () => void;
  onDisconnected: (reason: string) => void;
  onUserPcm48k: (samples: Int16Array) => void;
}

export class BridgeWebRtcPeer {
  private readonly pc: RTCPeerConnection;
  private readonly sendTrack: MediaStreamTrack;
  private readonly pacer: OpusPacer;
  private closed = false;
  private payloadType = 111;

  constructor(udpMin: number, udpMax: number, private readonly callbacks: WebRtcCallbacks) {
    this.pc = new RTCPeerConnection({
      icePortRange: [udpMin, udpMax],
      iceServers: [], // Pure LAN host candidates — zero external STUN/TURN needed
      codecs: {
        audio: [useOPUS()],
      },
    });

    this.sendTrack = new MediaStreamTrack({ kind: "audio" });
    this.pc.addTrack(this.sendTrack);

    let sentPackets = 0;
    this.pacer = new OpusPacer((payload, seq, timestamp, ssrc, marker) => {
      if (this.closed) return;
      const header = new RtpHeader({
        version: 2,
        padding: false,
        extension: false,
        marker,
        payloadType: this.payloadType,
        sequenceNumber: seq,
        timestamp,
        ssrc,
      });
      try {
        this.sendTrack.writeRtp(new RtpPacket(header, payload));
        sentPackets++;
        if (sentPackets === 1 || sentPackets % 100 === 0) {
          console.log(`[rtc] TX Opus packets=${sentPackets} pt=${this.payloadType} len=${payload.length}`);
        }
      } catch (err) {
        console.error("[rtc] writeRtp error:", err);
      }
    });

    this.pc.onIceCandidate.subscribe((candidate) => {
      if (!candidate || this.closed) return;
      this.callbacks.onIceCandidate({
        candidate: candidate.candidate,
        sdpMid: candidate.sdpMid ?? "0",
        sdpMLineIndex: candidate.sdpMLineIndex ?? 0,
      });
    });

    this.pc.connectionStateChange.subscribe((state) => {
      if (this.closed) return;
      if (state === "connected") {
        // Negotiate dynamic Opus payload type from remote SDP if present
        const opusPt = this.extractOpusPayloadType(this.pc.remoteDescription?.sdp ?? "");
        if (opusPt !== null) this.payloadType = opusPt;
        this.pacer.start();
        this.callbacks.onConnected();
      } else if (state === "failed" || state === "closed") {
        this.callbacks.onDisconnected(`rtc_${state}`);
      }
    });

    let recvPackets = 0;
    this.pc.onTrack.subscribe((track) => {
      if (track.kind !== "audio") return;
      console.log(`[rtc] RX audio track attached`);
      track.onReceiveRtp.subscribe((rtp) => {
        if (this.closed) return;
        recvPackets++;
        if (recvPackets === 1 || recvPackets % 100 === 0) {
          console.log(`[rtc] RX Opus packets=${recvPackets} pt=${rtp.header.payloadType} len=${rtp.payload.length}`);
        }
        try {
          const pcm = this.pacer.decode(rtp.payload);
          if (pcm.length > 0) {
            this.callbacks.onUserPcm48k(pcm);
          }
        } catch (err) {
          if (recvPackets <= 3) console.error("[rtc] decode error:", err);
        }
      });
    });
  }

  async createOfferSdp(): Promise<string> {
    const offer = await this.pc.createOffer();
    await this.pc.setLocalDescription(offer);
    return this.pc.localDescription?.sdp ?? offer.sdp;
  }

  async setAnswerSdp(sdp: string): Promise<void> {
    await this.pc.setRemoteDescription({ type: "answer", sdp });
    const opusPt = this.extractOpusPayloadType(sdp);
    if (opusPt !== null) this.payloadType = opusPt;
  }

  async addRemoteIceCandidate(candidate: string, sdpMid: string | null, sdpMLineIndex: number | null): Promise<void> {
    if (this.closed || !candidate) return;
    await this.pc.addIceCandidate(
      new RTCIceCandidate({
        candidate,
        sdpMid: sdpMid ?? "0",
        sdpMLineIndex: sdpMLineIndex ?? 0,
      }),
    );
  }

  enqueueAiPcm48k(samples: Int16Array): void {
    if (this.closed) return;
    this.pacer.enqueuePcm48k(samples);
  }

  flushAiAudio(): void {
    this.pacer.flush();
  }

  getQueuedAudioMs(): number {
    return this.pacer.getQueuedDurationMs();
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.pacer.stop();
    try {
      this.pc.close();
    } catch {
      // Ignore double-close
    }
  }

  private extractOpusPayloadType(sdp: string): number | null {
    const match = sdp.match(/a=rtpmap:(\d+)\s+opus\/48000/i);
    return match ? Number.parseInt(match[1], 10) : null;
  }
}
