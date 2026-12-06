#!/usr/bin/env python3
"""
Clip Splitter website. Runs on your own computer.

Start it with the launcher (start-mac.command / start-windows.bat) or:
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

import clip_splitter as cs

BASE = Path(__file__).resolve().parent
JOBS_DIR = BASE / "web_clips"
JOBS: dict[str, dict] = {}
KEEP_HOURS = float(os.environ.get("KEEP_HOURS", "2"))          # delete clips after this long
MAX_MINUTES = float(os.environ.get("MAX_VIDEO_MINUTES", "120"))  # refuse longer videos
COOKIES = os.environ.get("YOUTUBE_COOKIES")                     # optional cookies.txt contents


def cleanup():
    """Delete finished jobs older than KEEP_HOURS so the server disk doesn't fill up."""
    cutoff = time.time() - KEEP_HOURS * 3600
    for job_id, job in list(JOBS.items()):
        if job.get("created", 0) < cutoff:
            shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
            JOBS.pop(job_id, None)

app = Flask(__name__)


def run_job(job_id: str, url: str, length: int, keep_leftover: bool):
    job = JOBS[job_id]
    work = JOBS_DIR / job_id
    try:
        job["status"] = "Downloading the video... (this can take a minute)"
        video, title = cs.download(url, work / "_download",
                                   cookies=COOKIES, max_seconds=MAX_MINUTES * 60)
        job["title"] = title
        total = cs.duration_of(video)

        def progress(n, start, total_):
            job["status"] = f"Making clip {n} of about {int(total_ // length) + 1}..."

        clips = cs.split(video, work / "clips", length, False, cs.safe_name(title),
                         keep_leftover=keep_leftover, progress=progress)
        shutil.rmtree(work / "_download", ignore_errors=True)
        job["clips"] = [{"name": c.name, "seconds": round(cs.duration_of(c), 1)} for c in clips]
        if not clips:
            job["status"] = f"The video is only {total:.0f} seconds long, so there was nothing to cut."
        else:
            job["status"] = "done"
    except Exception as e:  # show any problem on the page
        job["status"] = "error"
        job["error"] = str(e).replace("\x1b[0;31m", "").replace("\x1b[0m", "")


@app.get("/")
def index():
    return render_template_string(PAGE)


@app.post("/start")
def start():
    data = request.get_json(force=True)
    url = (data.get("url") or "").strip()
    if not url.startswith("http"):
        return jsonify(error="Please paste a full YouTube link (starting with https://)."), 400
    if not data.get("permission"):
        return jsonify(error="Please tick the box confirming you have permission to use this video."), 400
    length = 62 if str(data.get("length")) == "62" else 61
    cleanup()
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"status": "Starting...", "clips": [], "title": "", "created": time.time()}
    threading.Thread(target=run_job, args=(job_id, url, length, bool(data.get("leftover"))),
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
  input[type=text]{width:100%;box-sizing:border-box;font-size:16px;padding:12px;border:1px solid #ccc;border-radius:8px}
  label{display:flex;gap:8px;align-items:flex-start;margin-top:14px;font-size:15px}
  select{font-size:15px;padding:4px}
  button,.btn{background:#e62117;color:#fff;border:0;border-radius:8px;padding:12px 20px;font-size:16px;
    cursor:pointer;margin-top:18px;text-decoration:none;display:inline-block}
  button:disabled{background:#aaa;cursor:default}
  .msg{margin-top:18px;font-size:15px} .err{color:#c00}
  ul{list-style:none;padding:0;margin:16px 0 0}
  li{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-top:1px solid #eee}
  li a{color:#e62117;font-weight:600;text-decoration:none}
  .small{font-size:13px;color:#777;margin-top:20px}
</style></head><body><main>
<h1>Clip Splitter</h1>
<p class="sub">Paste a YouTube link and get it cut into 1-minute clips you can download.</p>
<div class="card">
  <input type="text" id="url" placeholder="Paste YouTube link here, e.g. https://www.youtube.com/watch?v=...">
  <label>Clip length:
    <select id="length"><option value="61">1 min 1 sec (61s)</option><option value="62">1 min 2 sec (62s)</option></select>
  </label>
  <label><input type="checkbox" id="leftover"> Also give me the leftover piece at the end (shorter than a minute)</label>
  <label><input type="checkbox" id="permission"> I own this video or have permission to use it</label>
  <button id="go">Make clips</button>
  <div class="msg" id="msg"></div>
  <div id="result"></div>
</div>
<p class="small">Clips are kept for a couple of hours, so download them soon after they're made.</p>
</main>
<script>
const $ = id => document.getElementById(id);
$("go").onclick = async () => {
  $("msg").className = "msg"; $("msg").textContent = ""; $("result").innerHTML = "";
  const body = {url: $("url").value, length: $("length").value,
                leftover: $("leftover").checked, permission: $("permission").checked};
  const r = await fetch("/start", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok) { $("msg").className = "msg err"; $("msg").textContent = d.error; return; }
  $("go").disabled = true;
  poll(d.job);
};
async function poll(job) {
  const d = await (await fetch("/status/" + job)).json();
  if (d.status === "error") {
    $("go").disabled = false; $("msg").className = "msg err";
    $("msg").textContent = "Something went wrong: " + d.error;
    return;
  }
  if (d.status !== "done") { $("msg").textContent = d.status; setTimeout(() => poll(job), 1500); return; }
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
