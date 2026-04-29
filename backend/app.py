import io
import os
import sys
from flask import Flask, jsonify, request, send_file
from flask_cors import CORS
from gtts import gTTS
from env_loader import load_env_file

load_env_file()

from ai_service import MODEL_NAME, ask_ai, get_ai_client, speech_to_text
from db import (
    DatabaseConnectionError,
    delete_lesson_db,
    get_all_students,
    get_lesson_by_id,
    get_lessons,
    login_user,
    register_user,
    save_lesson_db,
    save_result,
)

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
app.config["UPLOAD_FOLDER"] = "uploads"
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

CORS(app, resources={r"/*": {"origins": "*"}})


def make_tts_file(text, lang="en", filename="response.mp3"):
    tts = gTTS(text=text, lang=lang)
    tts.save(filename)
    return filename


@app.route("/upload", methods=["POST"])
def upload_file():
    if "file" not in request.files:
        return jsonify({"error": "No file part"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No selected file"}), 400

    filename = file.filename
    file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(file_path)

    file_url = f"http://127.0.0.1:5000/uploads/{filename}"
    return jsonify({
        "message": "Upload success",
        "url": file_url,
        "filename": filename,
    }), 200


@app.route("/uploads/<filename>")
def get_uploaded_file(filename):
    return send_file(os.path.join(app.config["UPLOAD_FOLDER"], filename))


@app.route("/lessons", methods=["GET"])
def lessons():
    return jsonify(get_lessons())


@app.route("/students", methods=["GET"])
def students():
    return jsonify(get_all_students())


@app.route("/lesson/<int:lesson_id>", methods=["GET"])
def lesson_detail(lesson_id):
    lesson = get_lesson_by_id(lesson_id)
    if lesson:
        return jsonify(lesson)
    return jsonify({"error": "Lesson not found"}), 404


@app.route("/lesson/<int:lesson_id>", methods=["DELETE"])
def delete_lesson(lesson_id):
    deleted = delete_lesson_db(lesson_id)
    if deleted:
        return jsonify({"status": "success", "id": lesson_id, "message": "Lesson deactivated"}), 200
    return jsonify({"status": "error", "message": "Lesson not found"}), 404


@app.route("/ai-speaking", methods=["GET", "POST"])
def ai_speaking():
    if request.method == "GET":
        return jsonify({
            "message": "AI speaking API is running",
            "supported_modes": [
                "text_to_text",
                "speech_to_text",
                "text_to_speech",
                "speech_to_speech",
            ],
        })

    try:
        text = None
        context = None
        mode = "text_to_text"
        user_id = 1
        scenario_id = 1

        # JSON mode
        if request.is_json:
            data = request.get_json(silent=True) or {}
            text = data.get("message") or data.get("speech")
            context = data.get("context")
            mode = data.get("mode", "text_to_text")
            user_id = data.get("user_id", 1)
            scenario_id = data.get("scenario_id", 1)

        # Form-data mode with audio
        elif "audio" in request.files:
            audio = request.files["audio"]
            context = request.form.get("context")
            mode = request.form.get("mode", "speech_to_text")
            user_id = int(request.form.get("user_id", 1))
            scenario_id = int(request.form.get("scenario_id", 1))

            audio_path = os.path.join(app.config["UPLOAD_FOLDER"], "temp.wav")
            audio.save(audio_path)

            text = speech_to_text(audio_path)

            if not text:
                return jsonify({"error": "Speech not recognized"}), 400

        if mode not in ("text_to_text", "speech_to_text", "text_to_speech", "speech_to_speech"):
            return jsonify({"error": "Invalid mode"}), 400

        if not text:
            return jsonify({"error": "No speech or text provided"}), 400

        reply = ask_ai(text, context)

        # save session/log
        session_id = save_result(
            user_id=user_id,
            speech=text,
            ai_reply=reply,
            scenario_id=scenario_id,
            practice_mode=mode,
        )

        # text -> text
        if mode == "text_to_text":
            return jsonify({
                "session_id": session_id,
                "mode": mode,
                "input_text": text,
                "reply": reply,
            }), 200

        # speech -> text
        if mode == "speech_to_text":
            return jsonify({
                "session_id": session_id,
                "mode": mode,
                "transcript": text,
                "reply": reply,
            }), 200

        # text -> speech
        if mode == "text_to_speech":
            safe_reply = str(reply).encode("utf-8", errors="ignore").decode("utf-8")
            output_file = make_tts_file(safe_reply, lang="en", filename="response.mp3")
            return send_file(output_file, mimetype="audio/mpeg")

        # speech -> speech
        if mode == "speech_to_speech":
            safe_reply = str(reply).encode("utf-8", errors="ignore").decode("utf-8")
            output_file = make_tts_file(safe_reply, lang="en", filename="response.mp3")
            return send_file(output_file, mimetype="audio/mpeg")

        return jsonify({"error": "Unhandled mode"}), 500

    except Exception as exc:
        print("AI Speaking Error:", str(exc))
        return jsonify({"error": str(exc)}), 500


@app.route("/ai-assistant-file", methods=["POST"])
def ai_assistant_file():
    try:
        if "file" not in request.files:
            return jsonify({"error": "No file provided"}), 400

        file = request.files["file"]
        if not file or not file.filename:
            return jsonify({"error": "No selected file"}), 400

        prompt = request.form.get("prompt", "Summarize this content.")
        file_bytes = file.read()
        mime_type = file.content_type or "application/octet-stream"
        filename = file.filename.lower()

        if not file_bytes:
            return jsonify({"error": "Uploaded file is empty"}), 400

        from google.genai import types

        client = get_ai_client()

        if mime_type == "text/plain" or filename.endswith(".txt"):
            content_text = file_bytes.decode("utf-8", errors="ignore")
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=[prompt, content_text],
            )

        elif filename.endswith(".docx"):
            import xml.etree.ElementTree as ET
            import zipfile

            text_content = []
            try:
                with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
                    xml_content = archive.read("word/document.xml")
                    root = ET.fromstring(xml_content)
                    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

                    for para in root.findall(".//w:p", ns):
                        texts = para.findall(".//w:t", ns)
                        if texts:
                            text_content.append("".join([(text_node.text or "") for text_node in texts]))

                full_text = "\n".join(text_content).strip()
                if not full_text:
                    return jsonify({"error": "DOCX file does not contain readable text"}), 400

                response = client.models.generate_content(
                    model=MODEL_NAME,
                    contents=[prompt, full_text],
                )

            except Exception as exc:
                print("DOCX Extraction Error:", str(exc))
                return jsonify({"error": "Could not extract text from DOCX. Please try PDF, TXT, or image files."}), 400

        else:
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=[
                    prompt,
                    types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                ],
            )

        reply_text = response.text if getattr(response, "text", None) else ""
        if not reply_text.strip():
            return jsonify({"error": "AI processed the file but returned an empty result"}), 502

        return jsonify({"reply": reply_text}), 200

    except ValueError as exc:
        print("AI Assistant File Config Error:", str(exc))
        return jsonify({"error": str(exc)}), 500
    except Exception as exc:
        print("AI Assistant File Error:", str(exc))
        return jsonify({"error": f"AI processing failed: {str(exc)}"}), 500


@app.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    is_success = register_user(data)
    if is_success:
        return jsonify({"message": "Register success"}), 201
    return jsonify({"message": "Register failed"}), 500


@app.route("/login", methods=["GET", "POST"])
@app.route("/api/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return jsonify({
            "message": "Login endpoint is available. Send a POST request with username and password.",
            "method": "POST",
        }), 200

    data = request.get_json(silent=True) or {}
    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return jsonify({"message": "Username and password are required"}), 400

    try:
        user = login_user(username, password)
    except DatabaseConnectionError as exc:
        print("Login Database Error:", str(exc))
        return jsonify({"message": "Database is unavailable. Please try again later."}), 503

    if user:
        return jsonify({"message": "Login success", "user": user}), 200
    return jsonify({"message": "Invalid username or password"}), 401


@app.route("/save-lesson", methods=["POST"])
def save_lesson():
    try:
        data = request.get_json(silent=True) or {}
        saved = save_lesson_db(data)

        if not saved:
            return jsonify({"message": "Could not save lesson"}), 500

        lesson_id = saved["id"]
        lesson = get_lesson_by_id(lesson_id)

        return jsonify({
            "message": "Lesson saved successfully",
            "status": "success",
            "id": lesson_id,
            "lesson_id": lesson_id,
            "lesson": lesson,
        }), 200

    except Exception as exc:
        print("Save Error:", str(exc))
        return jsonify({"message": "Save lesson failed", "error": str(exc)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)