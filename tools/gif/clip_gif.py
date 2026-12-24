#!/usr/bin/env python3
"""대표님 유튜브 영상에서 블로그용 GIF를 만든다 (2026-12-21).

순서 (PUBLISH_PREP §1 「GIF」):
  1. list   채널 영상 목록에서 글 주제와 맞는 영상 찾기
  2. scan   영상 받기(720p) + 6초 간격 장면 모음 → 후보 구간 고르기
  3. zoom   후보 구간을 1초 간격 장면 모음으로 자세히 보기
  4. color  자막 띠를 덮을 배경색 재기 (단색 자료 화면일 때)
  5. make   구간 잘라 GIF + 확인 이미지 + 출처.txt 한 줄

장면 모음 칸 읽는 법: 왼쪽 위부터 오른쪽으로 1, 2, 3 … (가로 6칸 × 세로 5줄).
  칸 n의 시각 = 그 모음의 시작 초 + (n-1) × 간격 초. 각 모음의 시작 초는 실행 결과에 나온다.

필요한 것: yt-dlp, ffmpeg (brew install yt-dlp ffmpeg)
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
from datetime import date

COLS, ROWS = 6, 5


def run(cmd, capture=False):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("❌ 실패: " + " ".join(cmd[:3]) + " …\n" + (r.stderr or "")[-1500:])
    return r.stdout if capture else None


def need(tool):
    if subprocess.run(["which", tool], capture_output=True).returncode != 0:
        sys.exit(f"❌ {tool}이 없어요. 터미널에서 brew install {tool}")


def video_path(work, vid):
    return os.path.join(work, f"{vid}.mp4")


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", path], capture=True)
    return float(out.strip())


def fetch(work, vid):
    os.makedirs(work, exist_ok=True)
    p = video_path(work, vid)
    if os.path.exists(p):
        return p
    need("yt-dlp")
    print(f"영상 받는 중: {vid} (720p)")
    run(["yt-dlp", "-q", "--no-warnings", "-f",
         "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b[height<=720]",
         "--merge-output-format", "mp4", "-o", p, f"https://www.youtube.com/watch?v={vid}"])
    return p


def sheets(src, start, end, step, out_prefix):
    """start~end를 step초 간격으로 뽑아 6×5 모음 이미지들을 만든다."""
    per = COLS * ROWS
    n = max(1, math.floor((end - start) / step) + 1)
    made = []
    for k in range(math.ceil(n / per)):
        s = start + k * per * step
        cnt = min(per, n - k * per)
        out = f"{out_prefix}_{k + 1:02d}.jpg"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s:.2f}", "-t", f"{cnt * step:.2f}", "-i", src,
             "-vf", f"fps=1/{step},scale=320:-2,tile={COLS}x{ROWS}:padding=4:margin=4:color=white,format=yuvj420p",
             "-frames:v", "1", out])
        made.append((out, s))
    return made


def cmd_list(a):
    need("yt-dlp")
    url = a.channel.rstrip("/")
    if not url.startswith("http"):
        url = "https://www.youtube.com/" + (url if url.startswith("@") else "@" + url)
    out = run(["yt-dlp", "--flat-playlist", "--no-warnings", "-J", url + "/videos"], capture=True)
    data = json.loads(out)
    rows = []
    for e in data.get("entries") or []:
        t = e.get("title") or ""
        if a.grep and not any(g in t for g in a.grep):
            continue
        rows.append((e.get("id"), int(e.get("duration") or 0), t))
    for vid, d, t in rows[: a.limit]:
        print(f"{vid}\t{d // 60}:{d % 60:02d}\t{t}")
    print(f"— {len(rows)}개 (앞 {min(len(rows), a.limit)}개 표시)")


def cmd_scan(a):
    need("ffmpeg")
    src = fetch(a.work, a.vid)
    d = duration(src)
    made = sheets(src, 0, d, a.step, os.path.join(a.work, f"scan_{a.vid}"))
    print(f"영상 길이 {d:.0f}초 · {a.step}초 간격")
    for out, s in made:
        print(f"{out}\t시작 {s:.0f}초")


def cmd_zoom(a):
    need("ffmpeg")
    src = fetch(a.work, a.vid)
    made = sheets(src, a.start, a.end, a.step, os.path.join(a.work, f"zoom_{a.vid}_{int(a.start)}"))
    for out, s in made:
        print(f"{out}\t시작 {s:.1f}초 · {a.step}초 간격")


def cmd_color(a):
    """at초 화면에서 y줄 근처 픽셀 색을 잰다 (자막 띠 덮을 색)."""
    need("ffmpeg")
    src = fetch(a.work, a.vid)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a.at}", "-i", src, "-frames:v", "1",
                          "-vf", f"format=rgb24,crop=1:1:{a.x}:{a.y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    if len(raw) < 3:
        sys.exit("❌ 색을 못 읽었어요. 시각·좌표를 확인해 주세요.")
    print("#{:02X}{:02X}{:02X}".format(raw[0], raw[1], raw[2]))


def cmd_make(a):
    need("ffmpeg")
    src = fetch(a.work, a.vid)
    if a.end - a.start > 10:
        print("⚠️ 10초가 넘어요. 규칙은 5초 안팎이에요.")
    pre = []
    if a.cover:  # 예: 648:#FAF7F6  → y 648부터 아래 끝까지 그 색으로 덮기
        y, col = a.cover.split(":", 1)
        pre.append(f"drawbox=x=0:y={int(y)}:w=iw:h=ih-{int(y)}:color={col.replace('#', '0x')}:t=fill")
    if a.crop:  # 예: 850:478:230:50  (w:h:x:y)
        w, h = [int(v) for v in a.crop.split(":")[:2]]
        if abs(w / h - 16 / 9) > 0.02:
            print(f"⚠️ 자른 비율이 16:9가 아니에요 ({w}:{h}). 늘어나 보일 수 있어요.")
        pre.append(f"crop={a.crop}")
    # 색 설정 = 오너 12-19 최종 (12-21 재확인). hqdn3d로 잡티를 줄이고, 디더링은 끈다.
    # 왜: sierra2_4a 같은 디더링이 입술·피부에 다른 색 점을 찍어 색이 탁해 보였음(확대 비교로 확인).
    base = ",".join(pre + ["hqdn3d=4:4:6:6", f"fps={a.fps}", f"scale={a.width}:-2:flags=lanczos"])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    vf = (f"{base},split[s0][s1];[s0]palettegen=max_colors=256:stats_mode=full:reserve_transparent=0[p];"
          f"[s1][p]paletteuse=dither=none:diff_mode=rectangle")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a.start}", "-t", f"{a.end - a.start}",
         "-i", src, "-filter_complex", vf, "-loop", "0", a.out])
    chk = os.path.join(a.work, os.path.splitext(os.path.basename(a.out))[0] + "_확인.jpg")
    run(["ffmpeg", "-v", "error", "-y", "-i", a.out, "-vf",
         f"fps=1,scale=320:-2,tile=4x2:padding=4:margin=4:color=white,format=yuvj420p", "-frames:v", "1", chk])
    kb = os.path.getsize(a.out) // 1024
    print(f"✅ {a.out} ({kb}KB)\n확인 이미지: {chk}")
    if kb > 10 * 1024:
        print("⚠️ 10MB가 넘어요. --width 400이나 구간을 줄여 보세요.")
    if a.note:
        title = a.title or ""
        if not title:
            try:
                title = run(["yt-dlp", "--no-warnings", "--print", "title",
                             f"https://www.youtube.com/watch?v={a.vid}"], capture=True).strip()
            except SystemExit:
                title = ""
        how = []
        if a.cover:
            how.append(f"자막 띠를 배경색 {a.cover.split(':', 1)[1]}로 덮음")
        if a.crop:
            how.append("자막·로고 빼고 16:9로 자름")
        line = (f"{os.path.basename(a.out)} — 대표님 유튜브 {a.vid} 「{title}」 "
                f"{a.start:g}~{a.end:g}초, {a.note}. "
                + (", ".join(how) + ", " if how else "")
                + f"hqdn3d=4:4:6:6(잡티 줄이기) → {a.fps}fps → {a.width}×{a.width * 9 // 16} lanczos → "
                + "palettegen 256색 stats_mode=full reserve_transparent=0 → paletteuse dither=none diff_mode=rectangle")
        src_txt = os.path.join(os.path.dirname(os.path.abspath(a.out)), "출처.txt")
        with open(src_txt, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(f"출처.txt에 한 줄 추가: {line}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--work", default=os.path.join(os.environ.get("TMPDIR", "/tmp"), "blog_gif"),
                   help="영상·장면 모음 둘 작업 폴더 (기본: 임시 폴더/blog_gif)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("list", help="채널 영상 목록")
    s.add_argument("channel", help="@채널핸들 또는 채널 주소")
    s.add_argument("--grep", nargs="*", help="제목에 이 말이 든 것만 (여럿이면 하나라도)")
    s.add_argument("--limit", type=int, default=40)
    s.set_defaults(f=cmd_list)

    s = sub.add_parser("scan", help="영상 받기 + 전체 장면 모음")
    s.add_argument("vid")
    s.add_argument("--step", type=float, default=6)
    s.set_defaults(f=cmd_scan)

    s = sub.add_parser("zoom", help="구간 자세히 (1초 간격)")
    s.add_argument("vid")
    s.add_argument("start", type=float)
    s.add_argument("end", type=float)
    s.add_argument("--step", type=float, default=1)
    s.set_defaults(f=cmd_zoom)

    s = sub.add_parser("color", help="자막 띠 덮을 배경색 재기")
    s.add_argument("vid")
    s.add_argument("--at", type=float, required=True, help="몇 초 화면")
    s.add_argument("--x", type=int, default=20)
    s.add_argument("--y", type=int, required=True)
    s.set_defaults(f=cmd_color)

    s = sub.add_parser("make", help="GIF 만들기")
    s.add_argument("vid")
    s.add_argument("start", type=float)
    s.add_argument("end", type=float)
    s.add_argument("--out", required=True, help="글 사진 폴더/키워드_NN.gif")
    s.add_argument("--cover", help="단색 자료 화면: 'y:#색' — y줄부터 아래를 그 색으로 덮기 (예 648:#FAF7F6)")
    s.add_argument("--crop", help="실사 화면: 'w:h:x:y' — 자막·로고 빼고 16:9로 자르기 (예 850:478:230:50)")
    s.add_argument("--width", type=int, default=480)
    s.add_argument("--fps", type=int, default=10)
    s.add_argument("--note", help="출처.txt에 적을 장면 설명 + 글 속 위치. 주면 출처.txt에 한 줄 추가")
    s.add_argument("--title", help="영상 제목 (없으면 유튜브에서 읽음)")
    s.set_defaults(f=cmd_make)

    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
