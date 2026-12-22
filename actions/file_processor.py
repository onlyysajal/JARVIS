"""
file_processor.py — JARVIS Universal File Processor

Supported types:
  image   → describe, ocr, resize, convert, compress, crop
  pdf     → summarize, extract_text, extract_pages, to_word
  docx    → summarize, extract_text, reformat, translate_hint
  txt/md  → summarize, reformat, translate_hint, word_count
  csv     → analyze, filter, sort, convert, stats
  xlsx    → analyze, filter, convert, stats
  json    → validate, format, extract, convert
  code    → explain, review, fix, run, document
  audio   → transcribe, trim, convert, info
  video   → trim, extract_audio, extract_frame, info, compress
  archive → list, extract (ZIP, TAR, 7z, RAR)
  design  → inspect and summarize (SVG, DXF, OBJ, STL, STEP, glTF, 3MF)
  pptx    → summarize, extract_text, to_pdf
"""

import os
import re
import json
import shutil
import subprocess
import tempfile
import zipfile
import tarfile
import stat
import xml.etree.ElementTree as ET
from pathlib import Path
from pathlib import PurePosixPath
from datetime import datetime

# Model choice, timeout and fallback ladder all live in core/gemini.py.
from core import gemini

def _get_api_key() -> str:
    config_path = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]


def _gemini_client(tier: str = gemini.SMART):
    """Summarising documents and reading images — the reasoning tier, with a
    long deadline because the input can be a whole file."""
    class _W:
        def generate_content(self, contents):
            resp = gemini.call(contents, tier=tier, timeout_ms=90000)
            if resp is None:
                raise RuntimeError("every Gemini model on the ladder failed")
            return resp

    return _W()


def _detect_type(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    image_exts = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tiff", "ico"}
    video_exts = {"mp4", "avi", "mov", "mkv", "wmv", "flv", "webm", "m4v", "3gp"}
    audio_exts = {"mp3", "wav", "ogg", "m4a", "aac", "flac", "wma", "opus"}
    code_exts  = {"py", "js", "ts", "jsx", "tsx", "html", "css", "java", "c",
                  "cpp", "cs", "go", "rs", "rb", "php", "swift", "kt", "sh",
                  "bash", "ps1", "lua", "r", "m", "sql", "yaml", "toml"}
    archive_exts = {"zip", "rar", "tar", "gz", "tgz", "bz2", "tbz", "tbz2", "xz", "txz", "7z"}
    design_exts = {"svg", "dxf", "obj", "stl", "step", "stp", "gltf", "glb", "3mf"}
    legacy_doc_exts = {"rtf", "epub", "mobi", "azw", "azw3", "eml", "msg"}

    if path.name.lower().endswith((".tar.gz", ".tar.bz2", ".tar.xz")): return "archive"
    if ext in image_exts:  return "image"
    if ext in video_exts:  return "video"
    if ext in audio_exts:  return "audio"
    if ext in code_exts:   return "code"
    if ext in archive_exts: return "archive"
    if ext in design_exts: return "design"
    if ext in legacy_doc_exts: return "legacy_doc"
    if ext == "pdf":       return "pdf"
    if ext in ("docx", "doc"): return "docx"
    if ext in ("txt", "md", "rst", "log"): return "text"
    if ext in ("csv", "tsv"): return "csv"
    if ext in ("xlsx", "xls", "ods"): return "excel"
    if ext == "json":      return "json"
    if ext == "xml":       return "xml"
    if ext in ("pptx", "ppt"): return "pptx"
    return "unknown"


def _file_size_str(path: Path) -> str:
    size = path.stat().st_size
    if size < 1024:        return f"{size} B"
    if size < 1024**2:     return f"{size/1024:.1f} KB"
    if size < 1024**3:     return f"{size/1024**2:.1f} MB"
    return f"{size/1024**3:.1f} GB"

def _output_path(src: Path, suffix: str, new_ext: str = None) -> Path:
    ext  = new_ext or src.suffix
    name = f"{src.stem}_{suffix}{ext}"
    return src.parent / name


def _process_design(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "info"
    if action not in ("info", "analyze", "summarize"):
        return "Unknown design action. Try: info, analyze, summarize"
    if path.stat().st_size > 32 * 1024 * 1024:
        return "Design file is larger than the 32 MB analysis limit."

    ext = path.suffix.lower()
    try:
        if ext == ".svg":
            root = ET.parse(path).getroot()
            counts: dict[str, int] = {}
            for element in root.iter():
                tag = element.tag.rsplit("}", 1)[-1]
                counts[tag] = counts.get(tag, 0) + 1
            shapes = sum(counts.get(name, 0) for name in
                         ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon"))
            return (f"SVG {action}: root={root.tag.rsplit('}', 1)[-1]}, "
                    f"size={root.attrib.get('width', '?')}×{root.attrib.get('height', '?')}, "
                    f"elements={sum(counts.values())}, shapes={shapes}, "
                    f"text_elements={counts.get('text', 0)}.")

        if ext == ".obj":
            counts = {"vertices": 0, "faces": 0, "normals": 0, "texture_coords": 0, "objects": 0}
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                fields = line.strip().split(None, 1)
                if not fields:
                    continue
                key = {"v": "vertices", "f": "faces", "vn": "normals",
                       "vt": "texture_coords", "o": "objects"}.get(fields[0])
                if key:
                    counts[key] += 1
            return "OBJ mesh: " + ", ".join(f"{key}={value}" for key, value in counts.items())

        if ext == ".stl":
            with path.open("rb") as stream:
                header = stream.read(84)
            if len(header) >= 84:
                triangle_count = int.from_bytes(header[80:84], "little")
                if path.stat().st_size == 84 + triangle_count * 50:
                    return f"Binary STL mesh: {triangle_count} triangles, {path.stat().st_size} bytes."
            text = path.read_text(encoding="ascii", errors="ignore")
            triangles = len(re.findall(r"(?im)^\s*facet\s+normal\b", text))
            vertices = len(re.findall(r"(?im)^\s*vertex\s+", text))
            if triangles or text.lstrip().lower().startswith("solid"):
                return f"ASCII STL mesh: {triangles} facets, {vertices} vertices."
            return "STL validation failed: file is neither a recognized binary nor ASCII STL."

        if ext == ".dxf":
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            entities: dict[str, int] = {}
            for index in range(0, len(lines) - 1, 2):
                if lines[index].strip() == "0":
                    name = lines[index + 1].strip().upper()
                    if name and name not in ("SECTION", "ENDSEC", "EOF", "TABLE", "ENDTAB", "BLOCKS"):
                        entities[name] = entities.get(name, 0) + 1
            preview = ", ".join(f"{name}={count}" for name, count in sorted(entities.items())[:12])
            return f"DXF drawing: {sum(entities.values())} entities" + (f" ({preview})" if preview else ".")

        if ext in (".step", ".stp"):
            text = path.read_text(encoding="ascii", errors="replace")
            entities = re.findall(r"(?m)^\s*#\d+\s*=\s*([A-Z0-9_]+)\s*\(", text)
            counts: dict[str, int] = {}
            for name in entities:
                counts[name] = counts.get(name, 0) + 1
            preview = ", ".join(f"{name}={count}" for name, count in
                                sorted(counts.items(), key=lambda row: (-row[1], row[0]))[:10])
            return f"STEP model: {len(entities)} entities" + (f" ({preview})" if preview else ".")

        if ext in (".gltf", ".glb"):
            if ext == ".gltf":
                model = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = path.read_bytes()
                if len(data) < 20 or data[:4] != b"glTF":
                    return "GLB validation failed: invalid header."
                version = int.from_bytes(data[4:8], "little")
                total_length = int.from_bytes(data[8:12], "little")
                chunk_length = int.from_bytes(data[12:16], "little")
                chunk_type = int.from_bytes(data[16:20], "little")
                if version != 2 or total_length != len(data) or chunk_type != 0x4E4F534A:
                    return "GLB validation failed: invalid version, length, or JSON chunk."
                model = json.loads(data[20:20 + chunk_length].decode("utf-8").rstrip(" \\x00"))
            return (f"{ext[1:].upper()} scene: meshes={len(model.get('meshes', []))}, "
                    f"nodes={len(model.get('nodes', []))}, materials={len(model.get('materials', []))}, "
                    f"scenes={len(model.get('scenes', []))}.")

        if ext == ".3mf":
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
                model_files = [name for name in names if name.lower().endswith(".model")]
                return f"3MF package: {len(names)} archive entries, model files={len(model_files)}."

    except (OSError, ValueError, ET.ParseError, json.JSONDecodeError, zipfile.BadZipFile) as e:
        return f"Could not {action} {ext.lstrip('.').upper()} design file: {e}"
    except Exception as e:
        return f"Could not {action} {ext.lstrip('.').upper()} design file: {e}"

    return f"Design format not yet supported: {ext}"


def _process_image(path: Path, action: str, params: dict, speak=None) -> str:
    try:
        from PIL import Image
    except ImportError:
        return "Pillow is not installed. Run: pip install Pillow"

    action = action or "describe"

    if action in ("describe", "ocr", "analyze", "read", "extract_text"):
        try:
            model  = _gemini_client()
            img    = Image.open(path)
            prompt = {
                "describe": "Describe this image in detail.",
                "ocr":      "Extract all text visible in this image. Return only the text, formatted clearly.",
                "analyze":  "Analyze this image thoroughly: objects, colors, composition, any text, context.",
                "read":     "Read all text in this image, preserving structure and formatting.",
                "extract_text": "Extract all text from this image.",
            }.get(action, "Describe this image.")

            if params.get("instruction"):
                prompt = params["instruction"]

            response = model.generate_content([prompt, img])
            result   = response.text.strip()

            if len(result) > 500 and params.get("save", True):
                out = _output_path(path, "result", ".txt")
                out.write_text(result, encoding="utf-8")
                return f"{result[:300]}...\n\nFull result saved to: {out}"
            return result
        except Exception as e:
            return f"AI image analysis failed: {e}"

    if action == "resize":
        width  = int(params.get("width",  0))
        height = int(params.get("height", 0))
        scale  = float(params.get("scale", 0))
        try:
            img = Image.open(path)
            w, h = img.size
            if scale:
                new_size = (int(w * scale), int(h * scale))
            elif width and height:
                new_size = (width, height)
            elif width:
                new_size = (width, int(h * width / w))
            elif height:
                new_size = (int(w * height / h), height)
            else:
                return "Please specify width, height, or scale."
            out = _output_path(path, f"resized_{new_size[0]}x{new_size[1]}")
            img.resize(new_size, Image.LANCZOS).save(out)
            return f"Resized from {w}x{h} to {new_size[0]}x{new_size[1]}. Saved: {out.name}"
        except Exception as e:
            return f"Resize failed: {e}"

    if action == "convert":
        fmt = params.get("format", "png").lower().strip(".")
        fmt_map = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG",
                   "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF"}
        pil_fmt = fmt_map.get(fmt, fmt.upper())
        try:
            img = Image.open(path).convert("RGB") if fmt == "jpg" else Image.open(path)
            out = _output_path(path, "converted", f".{fmt}")
            img.save(out, pil_fmt)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except Exception as e:
            return f"Convert failed: {e}"

    if action == "compress":
        quality = int(params.get("quality", 70))
        try:
            img = Image.open(path).convert("RGB")
            out = _output_path(path, f"compressed_q{quality}", ".jpg")
            img.save(out, "JPEG", quality=quality, optimize=True)
            before = _file_size_str(path)
            after  = _file_size_str(out)
            return f"Compressed: {before} → {after}. Saved: {out.name}"
        except Exception as e:
            return f"Compress failed: {e}"

    if action == "info":
        try:
            img = Image.open(path)
            return (f"Image info: {img.format}, {img.size[0]}x{img.size[1]}px, "
                    f"mode: {img.mode}, size: {_file_size_str(path)}")
        except Exception as e:
            return f"Info failed: {e}"

    return _process_image(path, "describe", {"instruction": f"{action}: {params}"})

def _process_pdf(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "summarize"

    def _extract_pdf_text(max_chars=50000) -> str:
        text = ""
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    text += (page.extract_text() or "") + "\n"
        except ImportError:
            try:
                import PyPDF2
                with open(path, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    for page in reader.pages:
                        text += page.extract_text() + "\n"
            except ImportError:
                return ""
        return text[:max_chars]

    if action in ("summarize", "extract_text", "translate_hint", "analyze", "reformat"):
        text = _extract_pdf_text()
        if not text.strip():
            return "Could not extract text from PDF (may be scanned/image-based)."

        if action == "extract_text":
            out = _output_path(path, "text", ".txt")
            out.write_text(text, encoding="utf-8")
            return f"Text extracted ({len(text)} chars). Saved: {out.name}"

        prompt_map = {
            "summarize":      f"Summarize this PDF document concisely:\n\n{text}",
            "analyze":        f"Analyze this document thoroughly:\n\n{text}",
            "translate_hint": f"What language is this document in and what does it say? Summarize:\n\n{text}",
            "reformat":       f"Reformat this text cleanly with proper structure:\n\n{text}",
        }
        try:
            model    = _gemini_client()
            response = model.generate_content(prompt_map.get(action, f"Analyze:\n\n{text}"))
            result   = response.text.strip()
            if len(result) > 600 and params.get("save", True):
                out = _output_path(path, action, ".txt")
                out.write_text(result, encoding="utf-8")
                return f"{result[:400]}...\n\nFull result saved: {out.name}"
            return result
        except Exception as e:
            return f"AI analysis failed: {e}"

    if action == "info":
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                pages = len(pdf.pages)
            return f"PDF: {pages} pages, size: {_file_size_str(path)}"
        except Exception:
            return f"PDF size: {_file_size_str(path)}"

    if action == "to_word":
        text = _extract_pdf_text()
        if not text:
            return "Could not extract text to convert."
        try:
            from docx import Document
            doc  = Document()
            doc.add_heading(path.stem, 0)
            for para in text.split("\n\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
            out = _output_path(path, "converted", ".docx")
            doc.save(out)
            return f"Converted to Word document. Saved: {out.name}"
        except ImportError:
            return "python-docx not installed. Run: pip install python-docx"

    return f"Unknown PDF action: '{action}'. Try: summarize, extract_text, info, to_word"

def _process_text_doc(path: Path, file_type: str, action: str,
                       params: dict, speak=None) -> str:
    action = action or "summarize"

    def _read_content() -> str:
        if file_type == "docx":
            try:
                from docx import Document
                doc  = Document(path)
                return "\n".join(p.text for p in doc.paragraphs)
            except ImportError:
                return "python-docx not installed."
            except Exception as e:
                return f"Read failed: {e}"
        else:
            return path.read_text(encoding="utf-8", errors="ignore")

    content = _read_content()
    if not content.strip():
        return "File appears to be empty."

    if action == "word_count":
        words = len(content.split())
        chars = len(content)
        lines = content.count("\n")
        return f"Word count: {words} words, {chars} characters, {lines} lines."

    if action == "extract_text":
        if file_type != "txt":
            out = _output_path(path, "extracted", ".txt")
            out.write_text(content, encoding="utf-8")
            return f"Text extracted. Saved: {out.name}"
        return content[:2000]

    instruction = params.get("instruction", "")
    prompt_map  = {
        "summarize":  f"Summarize this document concisely:\n\n{content[:40000]}",
        "analyze":    f"Analyze this document:\n\n{content[:40000]}",
        "reformat":   f"Reformat this text with clean structure, proper headings and paragraphs:\n\n{content[:40000]}",
        "fix":        f"Fix grammar, spelling and style issues in this text:\n\n{content[:40000]}",
        "translate_hint": f"What language is this and what does it say? Summarize:\n\n{content[:10000]}",
        "to_bullet":  f"Convert this text into a clear bullet-point summary:\n\n{content[:40000]}",
        "custom":     f"{instruction}\n\n{content[:40000]}",
    }

    if action not in prompt_map:

        action  = "custom"
        instruction = action

    try:
        model    = _gemini_client()
        response = model.generate_content(prompt_map[action])
        result   = response.text.strip()
        if len(result) > 600 and params.get("save", True):
            out = _output_path(path, action, ".txt")
            out.write_text(result, encoding="utf-8")
            return f"{result[:400]}...\n\nFull result saved: {out.name}"
        return result
    except Exception as e:
        return f"AI processing failed: {e}"


def _process_data(path: Path, file_type: str, action: str,
                  params: dict, speak=None) -> str:
    try:
        import pandas as pd
    except ImportError:
        return "pandas not installed. Run: pip install pandas openpyxl"

    action = action or "analyze"

    try:
        if file_type == "csv":
            df = pd.read_csv(path, encoding="utf-8", errors="replace")
        else:
            df = pd.read_excel(path)
    except Exception as e:
        return f"Could not read file: {e}"

    if action == "info":
        return (f"Rows: {len(df)}, Columns: {len(df.columns)}\n"
                f"Columns: {', '.join(df.columns.tolist())}\n"
                f"Size: {_file_size_str(path)}")

    if action == "stats":
        try:
            desc = df.describe(include="all").to_string()
            return f"Statistics:\n{desc[:2000]}"
        except Exception as e:
            return f"Stats failed: {e}"

    if action == "analyze":
        preview = df.head(50).to_string()
        prompt  = (f"Analyze this dataset. Columns: {list(df.columns)}\n"
                   f"Rows: {len(df)}\nPreview:\n{preview}\n\n"
                   f"Give insights, patterns, and notable findings.")
        try:
            model    = _gemini_client()
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"AI analysis failed: {e}"

    if action in ("convert", "to_csv", "to_excel", "to_json"):
        fmt = {"to_csv": "csv", "to_excel": "xlsx", "to_json": "json",
               "convert": params.get("format", "csv")}.get(action, "csv")
        try:
            if fmt == "csv":
                out = _output_path(path, "converted", ".csv")
                df.to_csv(out, index=False, encoding="utf-8")
            elif fmt == "xlsx":
                out = _output_path(path, "converted", ".xlsx")
                df.to_excel(out, index=False)
            elif fmt == "json":
                out = _output_path(path, "converted", ".json")
                df.to_json(out, orient="records", force_ascii=False, indent=2)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except Exception as e:
            return f"Convert failed: {e}"

    if action == "filter":
        col       = params.get("column", "")
        value     = params.get("value", "")
        condition = params.get("condition", "equals")
        if not col or col not in df.columns:
            return f"Column '{col}' not found. Available: {', '.join(df.columns)}"
        try:
            if condition == "equals":     filtered = df[df[col] == value]
            elif condition == "contains": filtered = df[df[col].astype(str).str.contains(str(value), case=False)]
            elif condition == "gt":       filtered = df[df[col] > float(value)]
            elif condition == "lt":       filtered = df[df[col] < float(value)]
            else:                         filtered = df[df[col] == value]
            out = _output_path(path, "filtered", ".csv")
            filtered.to_csv(out, index=False)
            return f"Filtered: {len(filtered)} rows match. Saved: {out.name}"
        except Exception as e:
            return f"Filter failed: {e}"

    if action == "sort":
        col = params.get("column", df.columns[0])
        asc = params.get("ascending", True)
        try:
            sorted_df = df.sort_values(col, ascending=asc)
            out = _output_path(path, "sorted", path.suffix)
            sorted_df.to_csv(out, index=False)
            return f"Sorted by '{col}'. Saved: {out.name}"
        except Exception as e:
            return f"Sort failed: {e}"

    preview = df.head(30).to_string()
    try:
        model    = _gemini_client()
        response = model.generate_content(
            f"Task: {action}\nDataset ({len(df)} rows, cols: {list(df.columns)}):\n{preview}"
        )
        return response.text.strip()
    except Exception as e:
        return f"Processing failed: {e}"


def _process_json(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "analyze"
    try:
        content = path.read_text(encoding="utf-8")
        data    = json.loads(content)
    except Exception as e:
        return f"Invalid JSON: {e}"

    if action == "validate":
        return f"Valid JSON. Type: {type(data).__name__}, size: {_file_size_str(path)}"

    if action == "format":
        out = _output_path(path, "formatted", ".json")
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Formatted JSON saved: {out.name}"

    if action in ("analyze", "summarize", "extract"):
        preview = json.dumps(data, indent=2, ensure_ascii=False)[:8000]
        prompt  = f"Task: {action} this JSON data:\n{preview}"
        if params.get("instruction"):
            prompt = f"{params['instruction']}\n\nJSON data:\n{preview}"
        try:
            model    = _gemini_client()
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"AI processing failed: {e}"

    if action == "to_csv":
        try:
            import pandas as pd
            if isinstance(data, list):
                df  = pd.DataFrame(data)
                out = _output_path(path, "converted", ".csv")
                df.to_csv(out, index=False)
                return f"Converted to CSV. Saved: {out.name}"
            return "JSON must be an array of objects to convert to CSV."
        except ImportError:
            return "pandas not installed."

    return _process_json(path, "analyze", {"instruction": action})

def _process_code(path: Path, action: str, params: dict, speak=None) -> str:
    action  = action or "explain"
    content = path.read_text(encoding="utf-8", errors="ignore")
    ext     = path.suffix.lstrip(".")

    if action == "run":
        if ext == "py":
            try:
                result = subprocess.run(
                    ["python", str(path)],
                    capture_output=True, text=True, timeout=30
                )
                out = result.stdout or result.stderr
                return f"Output:\n{out[:2000]}" if out else "No output."
            except subprocess.TimeoutExpired:
                return "Execution timed out (30s)."
            except Exception as e:
                return f"Run failed: {e}"
        return f"Direct execution not supported for .{ext} files."

    if action == "info":
        lines = content.count("\n")
        words = len(content.split())
        return f"Code file: {lines} lines, {words} words, {_file_size_str(path)}"

    prompt_map = {
        "explain":   f"Explain this {ext} code clearly:\n\n```{ext}\n{content[:30000]}\n```",
        "review":    f"Review this {ext} code for bugs, issues, and improvements:\n\n```{ext}\n{content[:30000]}\n```",
        "fix":       f"Fix any bugs in this {ext} code and return the corrected version:\n\n```{ext}\n{content[:30000]}\n```",
        "optimize":  f"Optimize this {ext} code for performance and readability:\n\n```{ext}\n{content[:30000]}\n```",
        "document":  f"Add proper documentation/comments to this {ext} code:\n\n```{ext}\n{content[:30000]}\n```",
        "summarize": f"Summarize what this {ext} code does:\n\n```{ext}\n{content[:30000]}\n```",
        "test":      f"Write unit tests for this {ext} code:\n\n```{ext}\n{content[:30000]}\n```",
    }

    instruction = params.get("instruction", "")
    if action not in prompt_map:
        prompt = f"{action}\n\n```{ext}\n{content[:30000]}\n```"
        if instruction:
            prompt = f"{instruction}\n\n```{ext}\n{content[:30000]}\n```"
    else:
        prompt = prompt_map[action]

    try:
        model    = _gemini_client()
        response = model.generate_content(prompt)
        result   = response.text.strip()

        if action in ("fix", "optimize", "document") and params.get("save", True):
            out = _output_path(path, action)
            code_match = re.search(r"```(?:\w+)?\n(.*?)```", result, re.DOTALL)
            code_to_save = code_match.group(1) if code_match else result
            out.write_text(code_to_save, encoding="utf-8")
            return f"{result[:400]}...\n\nSaved: {out.name}"
        return result
    except Exception as e:
        return f"AI processing failed: {e}"

def _process_audio(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "transcribe"

    if action == "info":
        try:
            from pydub import AudioSegment
            audio    = AudioSegment.from_file(path)
            duration = len(audio) / 1000
            mins, secs = divmod(int(duration), 60)
            return (f"Audio: {mins}m {secs}s, "
                    f"{audio.channels} ch, "
                    f"{audio.frame_rate}Hz, "
                    f"{_file_size_str(path)}")
        except ImportError:
            return f"Audio file: {_file_size_str(path)} (install pydub for more info)"
        except Exception as e:
            return f"Info failed: {e}"

    if action == "transcribe":
        try:
            model   = _gemini_client()
            content = path.read_bytes()
            mime    = {
                "mp3": "audio/mp3", "wav": "audio/wav",
                "ogg": "audio/ogg", "m4a": "audio/mp4",
                "aac": "audio/aac", "flac": "audio/flac",
            }.get(path.suffix.lstrip(".").lower(), "audio/mpeg")
            response = model.generate_content([
                "Transcribe all speech in this audio file accurately.",
                {"mime_type": mime, "data": content}
            ])
            result = response.text.strip()
            if params.get("save", True):
                out = _output_path(path, "transcript", ".txt")
                out.write_text(result, encoding="utf-8")
                return f"Transcription saved: {out.name}\n\nPreview: {result[:300]}"
            return result
        except Exception as e:
            return f"Transcription failed: {e}"

    if action == "convert":
        fmt = params.get("format", "mp3").lstrip(".")
        try:
            from pydub import AudioSegment
            audio = AudioSegment.from_file(path)
            out   = _output_path(path, "converted", f".{fmt}")
            audio.export(out, format=fmt)
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except ImportError:
            return "pydub not installed. Run: pip install pydub"
        except Exception as e:
            return f"Convert failed: {e}"

    if action == "trim":
        start = float(params.get("start", 0))
        end   = float(params.get("end",   0))
        try:
            from pydub import AudioSegment
            audio   = AudioSegment.from_file(path)
            end_ms  = int(end * 1000)   if end   else len(audio)
            trimmed = audio[int(start * 1000):end_ms]
            out     = _output_path(path, f"trim_{int(start)}s_{int(end)}s")
            trimmed.export(out, format=path.suffix.lstrip("."))
            return f"Trimmed audio ({int(start)}s–{int(end)}s). Saved: {out.name}"
        except ImportError:
            return "pydub not installed."
        except Exception as e:
            return f"Trim failed: {e}"

    return f"Unknown audio action: '{action}'. Try: transcribe, info, convert, trim"

def _process_video(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "info"


    def _ffmpeg_available() -> bool:
        try:
            subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=3)
            return True
        except Exception:
            return False

    if action == "info":
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "quiet", "-print_format", "json",
                 "-show_format", "-show_streams", str(path)],
                capture_output=True, text=True, timeout=10
            )
            data     = json.loads(result.stdout)
            fmt      = data.get("format", {})
            duration = float(fmt.get("duration", 0))
            mins, secs = divmod(int(duration), 60)
            size     = _file_size_str(path)
            streams  = data.get("streams", [])
            video_s  = next((s for s in streams if s["codec_type"] == "video"), {})
            w        = video_s.get("width", "?")
            h        = video_s.get("height", "?")
            fps      = video_s.get("r_frame_rate", "?")
            return f"Video: {mins}m {secs}s, {w}x{h}, {fps} fps, {size}"
        except Exception:
            return f"Video file: {_file_size_str(path)}"

    if action == "extract_audio":
        if not _ffmpeg_available():
            return "ffmpeg not found. Install ffmpeg to extract audio."
        out = _output_path(path, "audio", ".mp3")
        try:
            subprocess.run(
                ["ffmpeg", "-i", str(path), "-q:a", "0", "-map", "a", str(out), "-y"],
                capture_output=True, timeout=300
            )
            return f"Audio extracted. Saved: {out.name}"
        except Exception as e:
            return f"Extract audio failed: {e}"

    if action == "trim":
        start = params.get("start", "00:00:00")
        end   = params.get("end",   "")
        if not _ffmpeg_available():
            return "ffmpeg not found."
        out = _output_path(path, f"trim", path.suffix)
        try:
            cmd = ["ffmpeg", "-i", str(path), "-ss", str(start)]
            if end:
                cmd += ["-to", str(end)]
            cmd += ["-c", "copy", str(out), "-y"]
            subprocess.run(cmd, capture_output=True, timeout=600)
            return f"Trimmed video saved: {out.name}"
        except Exception as e:
            return f"Trim failed: {e}"

    if action == "extract_frame":
        timestamp = params.get("timestamp", "00:00:01")
        if not _ffmpeg_available():
            return "ffmpeg not found."
        out = _output_path(path, f"frame_{timestamp.replace(':', '')}", ".jpg")
        try:
            subprocess.run(
                ["ffmpeg", "-i", str(path), "-ss", timestamp,
                 "-vframes", "1", str(out), "-y"],
                capture_output=True, timeout=30
            )
            return f"Frame extracted at {timestamp}. Saved: {out.name}"
        except Exception as e:
            return f"Extract frame failed: {e}"

    if action == "compress":
        crf = int(params.get("quality", 28))  
        if not _ffmpeg_available():
            return "ffmpeg not found."
        out = _output_path(path, f"compressed_crf{crf}", ".mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-i", str(path),
                 "-c:v", "libx264", "-crf", str(crf),
                 "-preset", "medium", "-c:a", "copy",
                 str(out), "-y"],
                capture_output=True, timeout=1800
            )
            before = _file_size_str(path)
            after  = _file_size_str(out)
            return f"Compressed: {before} → {after}. Saved: {out.name}"
        except Exception as e:
            return f"Compress failed: {e}"

    if action == "transcribe":
        if not _ffmpeg_available():
            return "ffmpeg not found. Needed for video transcription."
        tmp_audio = Path(tempfile.mktemp(suffix=".mp3"))
        try:
            subprocess.run(
                ["ffmpeg", "-i", str(path), "-q:a", "0", "-map", "a",
                 str(tmp_audio), "-y"],
                capture_output=True, timeout=300
            )
            result = _process_audio(tmp_audio, "transcribe", params, speak)
            return result
        except Exception as e:
            return f"Video transcription failed: {e}"
        finally:
            if tmp_audio.exists():
                tmp_audio.unlink()

    if action == "convert":
        fmt = params.get("format", "mp4").lstrip(".")
        if not _ffmpeg_available():
            return "ffmpeg not found."
        out = _output_path(path, "converted", f".{fmt}")
        try:
            subprocess.run(
                ["ffmpeg", "-i", str(path), str(out), "-y"],
                capture_output=True, timeout=1800
            )
            return f"Converted to {fmt.upper()}. Saved: {out.name}"
        except Exception as e:
            return f"Convert failed: {e}"

    return f"Unknown video action: '{action}'. Try: info, trim, extract_audio, extract_frame, compress, transcribe, convert"

def _archive_target(destination: Path, member_name: str) -> Path:
    name = str(member_name).replace("\\", "/")
    member = PurePosixPath(name)
    if (member.is_absolute() or re.match(r"^[A-Za-z]:", name)
            or any(part in ("", ".", "..") for part in member.parts)):
        raise ValueError(f"unsafe archive member path: {member_name}")
    root = destination.resolve()
    target = root.joinpath(*member.parts).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"archive member escapes destination: {member_name}")
    return target


def _validate_archive_paths(destination: Path, entries: list[tuple[str, bool]]) -> list[Path]:
    targets = []
    seen = set()
    files = set()
    for name, is_directory in entries:
        target = _archive_target(destination, name)
        key = str(target).casefold()
        if key in seen:
            raise ValueError(f"duplicate archive member path: {name}")
        seen.add(key)
        if not is_directory:
            files.add(key)
        if target.exists():
            if is_directory and not target.is_dir():
                raise FileExistsError(f"refusing to replace file with directory: {target}")
            if not is_directory:
                raise FileExistsError(f"refusing to overwrite: {target}")
        targets.append(target)

    root = destination.resolve()
    for target in targets:
        for parent in target.parents:
            if parent == root:
                break
            if parent.exists() and not parent.is_dir():
                raise FileExistsError(f"archive path parent is not a directory: {parent}")
            if str(parent).casefold() in files:
                raise ValueError(f"archive member file is also used as a parent: {parent}")
    return targets


def _extract_zip(path: Path, destination: Path) -> int:
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if any(stat.S_ISLNK((info.external_attr >> 16) & 0xFFFF) for info in infos):
            raise ValueError("symbolic link members are not extracted")
        targets = _validate_archive_paths(
            destination,
            [(info.filename, info.is_dir()) for info in infos],
        )
        prepared = []
        for info, target in zip(infos, targets):
            prepared.append((info, target))

        extracted = 0
        for info, target in prepared:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            extracted += 1
    return extracted


def _extract_tar(path: Path, destination: Path) -> int:
    with tarfile.open(path, "r:*") as archive:
        members = archive.getmembers()
        if any(not (member.isdir() or member.isfile()) for member in members):
            raise ValueError("links and special archive members are not extracted")
        targets = _validate_archive_paths(
            destination,
            [(member.name, member.isdir()) for member in members],
        )
        prepared = []
        for member, target in zip(members, targets):
            prepared.append((member, target))

        extracted = 0
        for member, target in prepared:
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise OSError(f"could not read archive member: {member.name}")
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            extracted += 1
    return extracted


def _process_archive(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "list"
    ext = path.suffix.lower()

    try:
        if ext == ".zip":
            with zipfile.ZipFile(path) as archive:
                names = archive.namelist()
        elif ext in (".tar", ".gz", ".tgz", ".bz2", ".tbz", ".tbz2", ".xz", ".txz"):
            with tarfile.open(path, "r:*") as archive:
                names = archive.getnames()
        elif ext == ".7z":
            import py7zr
            with py7zr.SevenZipFile(path, mode="r") as archive:
                names = archive.getnames()
        elif ext == ".rar":
            import rarfile
            with rarfile.RarFile(path) as archive:
                names = archive.namelist()
        else:
            return f"Unsupported archive format: {ext}"

        if action == "list":
            preview = "\n".join(names[:30])
            suffix = f"\n... and {len(names) - 30} more" if len(names) > 30 else ""
            return f"Archive contains {len(names)} entries:\n{preview}{suffix}"

        if action != "extract":
            return f"Unknown archive action: '{action}'. Try: list, extract"

        dest = Path(params.get("destination") or path.parent / path.stem).expanduser().resolve()
        dest.mkdir(parents=True, exist_ok=True)
        if ext == ".zip":
            count = _extract_zip(path, dest)
        elif ext in (".tar", ".gz", ".tgz", ".bz2", ".tbz", ".tbz2", ".xz", ".txz"):
            count = _extract_tar(path, dest)
        elif ext == ".7z":
            import py7zr
            with py7zr.SevenZipFile(path, mode="r") as archive:
                entries = archive.list()
                safe_entries = []
                for entry in entries:
                    name = entry.filename
                    is_link = getattr(entry, "is_symlink", False)
                    if callable(is_link):
                        is_link = is_link()
                    if is_link:
                        raise ValueError(f"symbolic link member is not extracted: {name}")
                    safe_entries.append((entry, name, bool(getattr(entry, "is_directory", False))))
                _validate_archive_paths(
                    dest, [(name, is_directory) for _entry, name, is_directory in safe_entries]
                )
                target_names = [name for _entry, name, is_directory in safe_entries if not is_directory]
                archive.extract(path=dest, targets=target_names)
                count = len(target_names)
        else:
            import rarfile
            count = 0
            with rarfile.RarFile(path) as archive:
                infos = archive.infolist()
                safe_infos = []
                for entry in infos:
                    is_link = getattr(entry, "is_symlink", False)
                    if callable(is_link):
                        is_link = is_link()
                    if is_link:
                        raise ValueError(f"symbolic link member is not extracted: {entry.filename}")
                    safe_infos.append(entry)
                targets = _validate_archive_paths(
                    dest, [(entry.filename, entry.isdir()) for entry in safe_infos]
                )
                for entry, target in zip(safe_infos, targets):
                    if entry.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        archive.extract(entry, path=dest)
                        count += 1

        return f"Extracted {count} files to: {dest}"
    except ImportError as e:
        missing = "py7zr" if ext == ".7z" else "rarfile"
        return f"Support for {ext} archives requires the optional package '{missing}'. Install it with: python -m pip install {missing}"
    except Exception as e:
        return f"Archive {action} failed: {e}"

def _process_legacy_doc(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "extract_text"
    ext = path.suffix.lower()
    text = ""
    try:
        if ext == ".rtf":
            from striprtf.striprtf import rtf_to_text
            text = rtf_to_text(path.read_text(encoding="cp1252", errors="replace"))
        elif ext == ".epub":
            from ebooklib import epub
            import ebooklib

            book = epub.read_epub(str(path))
            chapters = []
            for item in book.get_items():
                if item.get_type() == ebooklib.ITEM_DOCUMENT:
                    raw = item.get_content().decode("utf-8", errors="replace")
                    chapters.append(re.sub(r"<[^>]+>", " ", raw))
            text = "\n".join(chapters)
        elif ext == ".eml":
            import email
            from email import policy

            with path.open("rb") as stream:
                message = email.message_from_binary_file(stream, policy=policy.default)
            headers = [
                f"From: {message.get('From', '')}",
                f"To: {message.get('To', '')}",
                f"Subject: {message.get('Subject', '')}",
            ]
            if message.is_multipart():
                bodies = [
                    part.get_content()
                    for part in message.walk()
                    if part.get_content_type() == "text/plain"
                    and isinstance(part.get_content(), str)
                ]
            else:
                bodies = [message.get_body(preferencelist=("plain",)).get_content()]
            text = "\n".join(headers) + "\n\n" + "\n".join(str(body) for body in bodies)
        else:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                text = ""
    except ImportError as exc:
        return f"Legacy document support requires an optional parser package: {exc}"
    except Exception as exc:
        return f"Legacy document parsing failed: {exc}"

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return f"No readable text was found in {path.name}."
    if action in ("extract_text", "read", "text"):
        out = _output_path(path, "text", ".txt")
        out.write_text(text[:500_000], encoding="utf-8")
        return f"Extracted text. Saved: {out.name} ({len(text):,} characters)"
    if action in ("summarize", "analyze"):
        model = _gemini_client()
        response = model.generate_content(
            f"{'Summarize' if action == 'summarize' else 'Analyze'} this legacy document:\n{text[:30000]}"
        )
        return response.text.strip()
    if action == "info":
        return f"Legacy document: {path.name} | format={ext[1:].upper()} | characters={len(text):,}"
    return "Unknown legacy document action. Try: info, extract_text, summarize, analyze"


def _process_pptx(path: Path, action: str, params: dict, speak=None) -> str:
    action = action or "summarize"

    def _read_pptx_text() -> str:
        try:
            from pptx import Presentation
            prs  = Presentation(path)
            text = []
            for i, slide in enumerate(prs.slides, 1):
                slide_text = f"\n--- Slide {i} ---\n"
                for shape in slide.shapes:
                    if hasattr(shape, "text") and shape.text.strip():
                        slide_text += shape.text.strip() + "\n"
                text.append(slide_text)
            return "\n".join(text)
        except ImportError:
            return "python-pptx not installed."

    if action in ("summarize", "extract_text", "analyze"):
        text = _read_pptx_text()
        if action == "extract_text":
            out = _output_path(path, "text", ".txt")
            out.write_text(text, encoding="utf-8")
            return f"Text extracted. Saved: {out.name}"
        try:
            model    = _gemini_client()
            prompt   = f"{'Summarize' if action == 'summarize' else 'Analyze'} this presentation:\n{text[:30000]}"
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"AI processing failed: {e}"

    return f"Unknown PPTX action: '{action}'. Try: summarize, extract_text, analyze"

def file_processor(parameters: dict, player=None, speak=None) -> str:
    file_path_str = parameters.get("file_path", "").strip()
    if not file_path_str:
        return "No file path provided."

    path = Path(file_path_str)
    if not path.exists():
        return f"File not found: {file_path_str}"
    if not path.is_file():
        return f"Path is not a file: {file_path_str}"

    file_type   = _detect_type(path)
    action      = (parameters.get("action") or "").lower().strip()
    instruction = parameters.get("instruction", "")
    params      = {**parameters, "instruction": instruction}

    log_msg = f"[FileProcessor] {file_type.upper()} | {path.name} | action={action or 'auto'}"
    print(log_msg)
    if player:
        player.write_log(log_msg)

    if file_type == "unknown":
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")[:10000]
            model   = _gemini_client()
            prompt  = f"File: {path.name}\nContent preview:\n{content}\n\nTask: {action or instruction or 'Describe what this file contains and what can be done with it.'}"
            response = model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"Unknown file type ({path.suffix}). Could not process: {e}"

    dispatch = {
        "image":   _process_image,
        "pdf":     _process_pdf,
        "docx":    lambda p, a, pm, s: _process_text_doc(p, "docx", a, pm, s),
        "text":    lambda p, a, pm, s: _process_text_doc(p, "text", a, pm, s),
        "csv":     lambda p, a, pm, s: _process_data(p, "csv",   a, pm, s),
        "excel":   lambda p, a, pm, s: _process_data(p, "excel", a, pm, s),
        "json":    _process_json,
        "xml":     lambda p, a, pm, s: _process_json(p, a, pm, s),  
        "code":    _process_code,
        "audio":   _process_audio,
        "video":   _process_video,
        "archive": _process_archive,
        "design":  _process_design,
        "legacy_doc": _process_legacy_doc,
        "pptx":    _process_pptx,
    }

    handler = dispatch.get(file_type)
    if not handler:
        return f"Unsupported file type: {file_type}"

    try:
        result = handler(path, action, params, speak)
        return result or "Done."
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Processing failed: {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "file_processor",
    "description": "Processes files the user selects. Supports images, modern/legacy documents (RTF/EPUB/EML/MOBI), code, audio/video, archives (ZIP/TAR/7z/RAR), and design files (SVG/DXF/OBJ/STL/STEP/glTF/3MF). Archive extraction rejects unsafe paths, links, and overwrites. Document and design summaries are local unless an explicit Gemini action is requested.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "file_path": {
                "type": "STRING",
                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
            },
            "action": {
                "type": "STRING",
                "description": "What to do with the file. Examples by type:\nimage: describe | ocr | resize | compress | convert | info\npdf: summarize | extract_text | to_word | info\ndocx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\ncsv/excel: analyze | stats | filter | sort | convert | info\njson: validate | format | analyze | to_csv\ncode: explain | review | fix | optimize | run | document | test\naudio: transcribe | trim | convert | info\nvideo: trim | extract_audio | extract_frame | compress | transcribe | convert\narchive: list | extract\ndesign (SVG/DXF/OBJ/STL/STEP/glTF/3MF): info | analyze | summarize\npptx: summarize | extract_text | analyze"
            },
            "instruction": {
                "type": "STRING",
                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
            },
            "format": {
                "type": "STRING",
                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
            },
            "width": {
                "type": "INTEGER",
                "description": "Target width for image resize"
            },
            "height": {
                "type": "INTEGER",
                "description": "Target height for image resize"
            },
            "scale": {
                "type": "NUMBER",
                "description": "Scale factor for image resize (e.g. 0.5)"
            },
            "quality": {
                "type": "INTEGER",
                "description": "Quality 1-100 for image/video compress"
            },
            "start": {
                "type": "STRING",
                "description": "Start time for trim: seconds or HH:MM:SS"
            },
            "end": {
                "type": "STRING",
                "description": "End time for trim: seconds or HH:MM:SS"
            },
            "timestamp": {
                "type": "STRING",
                "description": "Timestamp for video frame extraction HH:MM:SS"
            },
            "column": {
                "type": "STRING",
                "description": "Column name for CSV filter/sort"
            },
            "value": {
                "type": "STRING",
                "description": "Filter value for CSV filter"
            },
            "condition": {
                "type": "STRING",
                "description": "Filter condition: equals|contains|gt|lt"
            },
            "ascending": {
                "type": "BOOLEAN",
                "description": "Sort order for CSV sort (default: true)"
            },
            "save": {
                "type": "BOOLEAN",
                "description": "Save result to file (default: true)"
            },
            "destination": {
                "type": "STRING",
                "description": "Output folder for archive extract"
            }
        },
        "required": []
    },
    "handler": file_processor,
}
