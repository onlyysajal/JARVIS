package com.sajal.sukuna

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Captures a single JPEG frame from the back or front camera using Camera2
 * without opening a camera UI, then closes the camera immediately.
 */
object CameraCaptureHelper {

    @SuppressLint("MissingPermission")
    fun captureSingleFrame(
        ctx: Context,
        facing: String = "back",
        onResult: (ByteArray?, String?) -> Unit,
    ) {
        val cm = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val wantFront = facing.trim().lowercase() == "front"
        val wantLens = if (wantFront) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK

        var chosenId: String? = null
        var sensorOrientation = 0
        for (id in cm.cameraIdList) {
            val chars = cm.getCameraCharacteristics(id)
            if (chars.get(CameraCharacteristics.LENS_FACING) == wantLens) {
                chosenId = id
                sensorOrientation = chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 0
                break
            }
        }
        if (chosenId == null) {
            chosenId = cm.cameraIdList.firstOrNull()
        }
        if (chosenId == null) {
            onResult(null, "No camera available on this device.")
            return
        }

        val thread = HandlerThread("sukuna-cam-cap").apply { start() }
        val handler = Handler(thread.looper)
        val finished = AtomicBoolean(false)
        var device: CameraDevice? = null
        var reader: ImageReader? = null

        fun finish(bytes: ByteArray?, err: String?) {
            if (!finished.compareAndSet(false, true)) return
            try { device?.close() } catch (_: Exception) {}
            try { reader?.close() } catch (_: Exception) {}
            try { thread.quitSafely() } catch (_: Exception) {}
            onResult(bytes, err)
        }

        handler.postDelayed({ finish(null, "Camera capture timed out.") }, 6500L)

        try {
            val r = ImageReader.newInstance(640, 480, ImageFormat.JPEG, 2)
            reader = r
            r.setOnImageAvailableListener({ ir ->
                val img = ir.acquireLatestImage() ?: return@setOnImageAvailableListener
                try {
                    val buf = img.planes[0].buffer
                    val raw = ByteArray(buf.remaining())
                    buf.get(raw)
                    val rotated = rotateAndCompress(raw, sensorOrientation, wantFront)
                    finish(rotated, null)
                } catch (e: Exception) {
                    finish(null, "Failed to process camera image: ${e.message}")
                } finally {
                    img.close()
                }
            }, handler)

            cm.openCamera(chosenId, object : CameraDevice.StateCallback() {
                override fun onOpened(cam: CameraDevice) {
                    device = cam
                    try {
                        val surface = r.surface
                        @Suppress("DEPRECATION")
                        cam.createCaptureSession(
                            listOf(surface),
                            object : CameraCaptureSession.StateCallback() {
                                override fun onConfigured(session: CameraCaptureSession) {
                                    try {
                                        val req = cam.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE).apply {
                                            addTarget(surface)
                                            set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE)
                                            set(CaptureRequest.CONTROL_AE_MODE, CaptureRequest.CONTROL_AE_MODE_ON)
                                        }
                                        // Allow brief auto-exposure settle with a slight delay before capture.
                                        handler.postDelayed({
                                            if (!finished.get()) {
                                                try {
                                                    session.capture(req.build(), null, handler)
                                                } catch (e: Exception) {
                                                    finish(null, "Camera capture failed: ${e.message}")
                                                }
                                            }
                                        }, 350L)
                                    } catch (e: Exception) {
                                        finish(null, "Capture request failed: ${e.message}")
                                    }
                                }

                                override fun onConfigureFailed(session: CameraCaptureSession) {
                                    finish(null, "Camera session configuration failed.")
                                }
                            },
                            handler
                        )
                    } catch (e: Exception) {
                        finish(null, "Failed to open camera session: ${e.message}")
                    }
                }

                override fun onDisconnected(cam: CameraDevice) {
                    finish(null, "Camera disconnected.")
                }

                override fun onError(cam: CameraDevice, error: Int) {
                    finish(null, "Camera error code $error.")
                }
            }, handler)
        } catch (e: Exception) {
            finish(null, "Camera open error: ${e.message}")
        }
    }

    private fun rotateAndCompress(raw: ByteArray, orientation: Int, mirror: Boolean): ByteArray {
        val bmp = BitmapFactory.decodeByteArray(raw, 0, raw.size) ?: return raw
        val m = Matrix()
        if (orientation != 0) m.postRotate(orientation.toFloat())
        if (mirror) m.postScale(-1f, 1f)
        val transformed = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
        val out = ByteArrayOutputStream()
        transformed.compress(Bitmap.CompressFormat.JPEG, 76, out)
        if (transformed !== bmp) transformed.recycle()
        bmp.recycle()
        return out.toByteArray()
    }
}
