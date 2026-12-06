#!/usr/bin/env python3
"""
Clip Splitter website: upload a video file and get it cut into 61- or 62-second clips.

Run locally with:
    python app.py
then open http://127.0.0.1:5055 in your browser.
"""
import io
import os
import time
import shutil
import threading
import uuid
import webbrowser
import zipfile
from pathlib import Path

from flask import Flask, abort, jsonify, render_template_string, request, send_file
from werkzeug.utils import secure_filename

import clip_splitter as cs

BASE = Path(__file__).resolve().parent
JOBS_DIR = BASE / "web_clips"
JOBS: dict[str, dict] = {}
KEEP_HOURS = float(os.environ.get("KEEP_HOURS", "2"))            # delete clips after this long
MAX_MINUTES = float(os.environ.get("MAX_VIDEO_MINUTES", "120"))  # refuse longer videos
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "1000"))     # largest file accepted
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}


def cleanup():
    """Delete jobs older than KEEP_HOURS so the server disk doesn't fill up."""
    cutoff = time.time() - KEEP_HOURS * 3600
    for job_id, job in list(JOBS.items()):
        if job.get("created", 0) < cutoff:
            shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
            JOBS.pop(job_id, None)


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


def run_job(job_id: str, video: Path, title: str, length: int, keep_leftover: bool, fast: bool):
    job = JOBS[job_id]
    work = JOBS_DIR / job_id
    try:
        job["status"] = "Checking the video..."
        try:
            total = cs.duration_of(video)
        except Exception:
            raise ValueError("That file doesn't look like a video ffmpeg can read.")
        if total > MAX_MINUTES * 60:
            raise ValueError(f"That video is longer than {MAX_MINUTES:.0f} minutes, which this site doesn't allow.")

        def progress(n, start, total_):
            job["status"] = f"Making clip {n} of about {int(total_ // length) + 1}..."

        clips = cs.split(video, work / "clips", length, fast, cs.safe_name(title),
                         keep_leftover=keep_leftover, progress=progress)
        shutil.rmtree(work / "_upload", ignore_errors=True)
        job["clips"] = [{"name": c.name, "seconds": round(cs.duration_of(c), 1)} for c in clips]
        if not clips:
            job["status"] = f"The video is only {total:.0f} seconds long, so there was nothing to cut."
        else:
            job["status"] = "done"
    except Exception as e:  # show any problem on the page
        shutil.rmtree(work / "_upload", ignore_errors=True)
        job["status"] = "error"
        job["error"] = str(e)


@app.errorhandler(413)
def too_big(_e):
    return jsonify(error=f"That file is too big. The limit is {MAX_UPLOAD_MB} MB."), 413


@app.get("/")
def index():
    return render_template_string(PAGE, max_mb=MAX_UPLOAD_MB)


@app.post("/start")
def start():
    f = request.files.get("video")
    if not f or not f.filename:
        return jsonify(error="Please choose a video file first."), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in VIDEO_EXTS:
        return jsonify(error="Please upload a video file (mp4, mov, m4v, mkv, webm or avi)."), 400
    if request.form.get("permission") != "true":
        return jsonify(error="Please tick the box confirming you have permission to use this video."), 400
    length = 62 if request.form.get("length") == "62" else 61
    cleanup()
    job_id = uuid.uuid4().hex[:10]
    upload_dir = JOBS_DIR / job_id / "_upload"
    upload_dir.mkdir(parents=True, exist_ok=True)
    video = upload_dir / f"input{ext}"
    f.save(video)
    title = Path(secure_filename(f.filename) or "video").stem
    JOBS[job_id] = {"status": "Starting...", "clips": [], "title": title, "created": time.time()}
    threading.Thread(target=run_job,
                     args=(job_id, video, title, length,
                           request.form.get("leftover") == "true",
                           request.form.get("fast") == "true"),
                     daemon=True).start()
    return jsonify(job=job_id)


@app.get("/status/<job_id>")
def status(job_id):
    if job_id not in JOBS:
        abort(404)
    return jsonify(JOBS[job_id])


@app.get("/clip/<job_id>/<name>")
def clip(job_id, name):
    job = JOBS.get(job_id)
    if not job or name not in {c["name"] for c in job["clips"]}:
        abort(404)
    return send_file(JOBS_DIR / job_id / "clips" / name, as_attachment=True)


@app.get("/zip/<job_id>")
def zip_all(job_id):
    job = JOBS.get(job_id)
    if not job or not job["clips"]:
        abort(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for c in job["clips"]:
            z.write(JOBS_DIR / job_id / "clips" / c["name"], c["name"])
    buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name=f"{cs.safe_name(job['title'])}_clips.zip")


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clip Splitter</title>
<style>
  body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f5f5f7;margin:0;color:#1d1d1f}
  main{max-width:640px;margin:48px auto;padding:0 20px}
  h1{margin:0 0 4px;font-size:28px} p.sub{margin:0 0 24px;color:#555}
  .card{background:#fff;border-radius:14px;padding:24px;box-shadow:0 1px 4px rgba(0,0,0,.08)}
  .drop{display:block;border:2px dashed #ccc;border-radius:10px;padding:22px;text-align:center;cursor:pointer;color:#555}
  .drop.has{border-color:#e62117;color:#1d1d1f}
  .drop input{display:none}
  label.opt{display:flex;gap:8px;align-items:flex-start;margin-top:14px;font-size:15px}
  select{font-size:15px;padding:4px}
  button,.btn{background:#e62117;color:#fff;border:0;border-radius:8px;padding:12px 20px;font-size:16px;
    cursor:pointer;margin-top:18px;text-decoration:none;display:inline-block}
  button:disabled{background:#aaa;cursor:default}
  .msg{margin-top:18px;font-size:15px} .err{color:#c00}
  progress{width:100%;margin-top:12px;display:none}
  ul{list-style:none;padding:0;margin:16px 0 0}
  li{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-top:1px solid #eee}
  li a{color:#e62117;font-weight:600;text-decoration:none}
  .small{font-size:13px;color:#777;margin-top:20px}
</style></head><body><main>
<h1>Clip Splitter</h1>
<p class="sub">Upload a video and get it cut into 1-minute clips you can download.</p>
<div class="card">
  <label class="drop" id="drop">
    <input type="file" id="file" accept="video/*,.mp4,.mov,.m4v,.mkv,.webm,.avi">
    <span id="fname">Click to choose a video file (or drag it here). Up to {{ max_mb }} MB.</span>
  </label>
  <label class="opt">Clip length:
    <select id="length"><option value="61">1 min 1 sec (61s)</option><option value="62">1 min 2 sec (62s)</option></select>
  </label>
  <label class="opt"><input type="checkbox" id="leftover"> Also give me the leftover piece at the end (shorter than a minute)</label>
  <label class="opt"><input type="checkbox" id="fast"> Fast mode: much quicker, but clips can come out several seconds longer or shorter than the length you picked</label>
  <label class="opt"><input type="checkbox" id="permission"> I own this video or have permission to use it</label>
  <button id="go">Make clips</button>
  <progress id="bar" max="100" value="0"></progress>
  <div class="msg" id="msg"></div>
  <div id="result"></div>
</div>
<p class="small">Clips are kept for a couple of hours, so download them soon after they're made.
The site may take up to a minute to wake up if nobody has used it for a while.</p>
</main>
<script>
const $ = id => document.getElementById(id);
const showName = () => {
  const f = $("file").files[0];
  $("fname").textContent = f ? `${f.name} (${(f.size / 1048576).toFixed(1)} MB)` : "Click to choose a video file.";
  $("drop").classList.toggle("has", !!f);
};
$("file").onchange = showName;
$("drop").ondragover = e => { e.preventDefault(); };
$("drop").ondrop = e => { e.preventDefault(); $("file").files = e.dataTransfer.files; showName(); };
const err = text => { $("msg").className = "msg err"; $("msg").textContent = text; $("go").disabled = false; $("bar").style.display = "none"; };

$("go").onclick = () => {
  $("msg").className = "msg"; $("msg").textContent = ""; $("result").innerHTML = "";
  const f = $("file").files[0];
  if (!f) return err("Please choose a video file first.");
  if (!$("permission").checked) return err("Please tick the box confirming you have permission to use this video.");
  const form = new FormData();
  form.append("video", f);
  form.append("length", $("length").value);
  form.append("leftover", $("leftover").checked);
  form.append("fast", $("fast").checked);
  form.append("permission", $("permission").checked);
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/start");
  xhr.upload.onprogress = e => {
    if (e.lengthComputable) { $("bar").value = 100 * e.loaded / e.total;
      $("msg").textContent = `Uploading... ${Math.round(100 * e.loaded / e.total)}%`; }
  };
  xhr.onload = () => {
    $("bar").style.display = "none";
    let d = {};
    try { d = JSON.parse(xhr.responseText); } catch (e) {}
    if (xhr.status !== 200) return err(d.error || `Upload failed (error ${xhr.status}).`);
    poll(d.job);
  };
  xhr.onerror = () => err("The upload failed. Check your connection and try again.");
  $("go").disabled = true; $("bar").value = 0; $("bar").style.display = "block";
  xhr.send(form);
};

async function poll(job) {
  const d = await (await fetch("/status/" + job)).json();
  if (d.status === "error") return err("Something went wrong: " + d.error);
  if (d.status !== "done") {
    $("msg").textContent = d.status;
    if (d.clips.length === 0 && !d.status.startsWith("The video is only")) { setTimeout(() => poll(job), 1500); return; }
    $("go").disabled = false; return;
  }
  $("go").disabled = false;
  $("msg").textContent = `Done! "${d.title}" was cut into ${d.clips.length} clips.`;
  const ul = document.createElement("ul");
  d.clips.forEach((c, i) => {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = `Clip ${i + 1} (${c.seconds}s)`;
    const a = document.createElement("a");
    a.href = `/clip/${job}/${encodeURIComponent(c.name)}`; a.textContent = "Download";
    li.append(name, a); ul.append(li);
  });
  const all = document.createElement("a");
  all.className = "btn"; all.href = "/zip/" + job; all.textContent = "Download all clips (.zip)";
  $("result").append(all, ul);
}
</script></body></html>"""


JOBS_DIR.mkdir(exist_ok=True)

if __name__ == "__main__":
    cs.check_ffmpeg()
    print("\n  Clip Splitter is running. Open http://127.0.0.1:5055 in your browser.")
    print("  Leave this window open while you use it. Close it to stop.\n")
    threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5055")).start()
    app.run(host="127.0.0.1", port=5055, debug=False)
