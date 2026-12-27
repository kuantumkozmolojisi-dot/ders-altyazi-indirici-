#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Termux için tek tek YouTube Türkçe altyazı indiricisi.

Kullanım:
  1) python ~/ders_altyazi_v2.py
  2) YouTube bağlantısını yapıştırıp Enter'a bas: hemen işler.
  3) İşin bitince Q yazıp Enter'a bas: dosyaları son kez paketler.

Önce normal/yükleyici tarafından eklenmiş Türkçe altyazıyı seçer.
Yoksa YouTube otomatik Türkçe altyazısına düşer. İngilizce veya başka
bir dil indirilmez. Video indirilmez; yalnızca altyazı alınır.
Python standart kütüphanesi dışında ek Python paketi gerektirmez.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

HOME = Path.home()
DOWNLOADS = HOME / "storage" / "downloads"
ROOT_NAME = "Ders_Altyazilari"
URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
SUPPORTED_SUBTITLE_EXTS = {".vtt", ".srt", ".ass", ".lrc", ".ttml", ".srv3", ".json3"}
TIMESTAMP_RE = re.compile(
    r"^(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}\s*-->\s*(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}"
)
WORD_RE = re.compile(r"[\wçğıöşüÇĞİÖŞÜ]+", re.UNICODE)


def now_text() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def can_write(path: Path) -> bool:
    """Android paylaşılan Downloads klasörüne yazma iznini kontrol et."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".ders_altyazi_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def choose_download_root() -> Path | None:
    if not can_write(DOWNLOADS):
        print("\nAndroid İndirilenler klasörüne erişemiyorum.")
        print("Termux'ta yalnızca bir kez şu komutu çalıştırıp Android iznini ver:")
        print("  termux-setup-storage")
        print("Sonra bu programı yeniden aç. Dosyalar gizli Termux klasörüne kaydedilmeyecek.\n")
        return None
    root = DOWNLOADS / ROOT_NAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def extract_url(line: str) -> str | None:
    match = URL_RE.search(line.strip())
    if not match:
        return None
    candidate = match.group(0).rstrip(")]>,.;\"'!؟")
    candidate = re.sub(r"/(?:Q|QUIT|EXIT)$", "", candidate, flags=re.IGNORECASE)
    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    if not (host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")):
        return None
    return candidate


def is_turkish_track(code: str) -> bool:
    value = code.strip().lower().replace("_", "-")
    return value == "tr" or value.startswith("tr-")


def track_rank(code: str) -> tuple[int, str]:
    """Türkçe varyantlar arasında en uygun tek izi seç."""
    value = code.strip().lower().replace("_", "-")
    if value == "tr-orig":
        rank = 0
    elif value == "tr":
        rank = 1
    elif value in {"tr-tr", "tr-tr-x", "tr-tr-x-autogen"}:
        rank = 2
    else:
        rank = 3
    return rank, value


def select_turkish_track(info: dict) -> tuple[str, str] | None:
    """(track_type, language_code); normal altyazı her zaman otomatikten önce."""
    for key, track_type in (("subtitles", "normal"), ("automatic_captions", "otomatik")):
        tracks = info.get(key) or {}
        codes = [str(code) for code in tracks if is_turkish_track(str(code))]
        if codes:
            return track_type, sorted(codes, key=track_rank)[0]
    return None


def run_command(command: list[str], timeout: int = 240) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout or ""
    except subprocess.TimeoutExpired:
        return 124, f"İşlem {timeout} saniyede tamamlanmadı (zaman aşımı)."
    except FileNotFoundError:
        return 127, "yt-dlp komutu bulunamadı. Termux'ta: pkg install python-yt-dlp -y"
    except OSError as exc:
        return 1, f"Komut çalıştırılamadı: {exc}"


def parse_json_output(output: str) -> dict | None:
    """yt-dlp çıktısındaki tek JSON nesnesini güvenli biçimde bul."""
    for line in reversed(output.splitlines()):
        text = line.strip()
        if text.startswith("{") and text.endswith("}"):
            try:
                value = json.loads(text)
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError:
                pass
    # Bazı sürümler JSON'u birden fazla satıra bölebilir.
    start = output.find("{")
    if start >= 0:
        try:
            value, _ = json.JSONDecoder().raw_decode(output[start:])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    return None


def safe_name(value: str, limit: int = 64) -> str:
    value = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    value = value[:limit].strip(" .")
    return value or "YouTube_Dersi"


def clean_caption_line(value: str) -> str:
    value = value.replace("\\N", " ").replace("\\n", " ")
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"\{[^}]*\}", "", value)
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def parse_xml_captions(raw: str) -> list[str]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    def local_name(node: ET.Element) -> str:
        return node.tag.rsplit("}", 1)[-1]

    # TTML <p>, srv biçimleri <p>/<text> kullanır; alt öğeler aynı satıra aittir.
    nodes = [node for node in root.iter() if local_name(node) in {"p", "text"}]
    cues: list[str] = []
    for node in nodes:
        for child in node.iter():
            if local_name(child) == "br":
                child.text = " "
        value = clean_caption_line("".join(node.itertext()))
        if value:
            cues.append(value)
    return cues


def parse_json3_captions(raw: str) -> list[str]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    cues: list[str] = []
    for event in data.get("events", []):
        parts = []
        for segment in event.get("segs", []) or []:
            text = segment.get("utf8", "")
            if text:
                parts.append(text)
        value = clean_caption_line("".join(parts))
        if value:
            cues.append(value)
    return cues


def read_caption_cues(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    suffix = path.suffix.lower()
    if suffix == ".json3":
        return parse_json3_captions(raw)
    if suffix in {".ttml", ".srv3"} or raw.lstrip().startswith("<?xml"):
        xml_cues = parse_xml_captions(raw)
        if xml_cues:
            return xml_cues

    if suffix == ".lrc":
        cues = []
        for line in raw.splitlines():
            line = re.sub(r"\[[0-9:.]+\]", "", line)
            if re.match(r"\[(ti|ar|al|by|re|ve):", line, re.I):
                continue
            line = clean_caption_line(line)
            if line:
                cues.append(line)
        return cues

    cues: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            value = clean_caption_line(" ".join(current))
            if value:
                cues.append(value)
            current.clear()

    lines = [item.strip().replace("\ufeff", "") for item in raw.splitlines()]
    seen_timestamp = False
    for position, line in enumerate(lines):
        if not line:
            flush()
            continue
        # Başlık sözcükleri büyük/küçük harfe duyarlı ve tam eşleşmeli:
        # "noter", "Notebook" gibi gerçek konuşma satırları silinmemeli.
        if re.match(r"(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)", line) or (
            not seen_timestamp and line.startswith(("Kind:", "Language:"))
        ):
            flush()
            continue
        if TIMESTAMP_RE.match(line):
            seen_timestamp = True
            flush()
            continue
        # Yalnızca SRT sıra numarasını atla; "1923" gibi konuşma satırını koru.
        if (re.fullmatch(r"\d+", line) and position + 1 < len(lines)
                and TIMESTAMP_RE.match(lines[position + 1])):
            continue
        if line.startswith("Dialogue:"):
            flush()
            parts = line.split(",", 9)
            if len(parts) == 10:
                cue = clean_caption_line(parts[-1])
                if cue:
                    cues.append(cue)
            continue
        current.append(line)
    flush()
    return cues


def token_list(value: str) -> list[str]:
    return [token.casefold() for token in WORD_RE.findall(value)]


def remove_first_words(value: str, count: int) -> str:
    matches = list(WORD_RE.finditer(value))
    if count <= 0 or len(matches) < count:
        return ""
    result = value[matches[count - 1].end():].lstrip(" ,.;:!?-–—")
    return result.strip()


def deduplicate_cues(cues: list[str], is_automatic: bool) -> list[str]:
    """Tekrar eden altyazı satırlarını ayıkla; otomatik izlerde örtüşmeyi kırp."""
    result: list[str] = []
    tail: list[str] = []  # Metne eklenmiş son sözcükler (örtüşme kontrolü için).
    for cue in cues:
        cue = re.sub(r"\s+", " ", cue).strip()
        current_tokens = token_list(cue)
        if not current_tokens:
            continue
        previous_tokens = token_list(result[-1]) if result else []
        if current_tokens == previous_tokens:
            continue
        added_tokens = current_tokens
        if is_automatic and result:
            # Kayan altyazı: yeni satırın başı, yazılan metnin sonunu tekrar ediyorsa
            # yalnızca yeni kısmı ayrı bir satır olarak ekle.
            overlap = 0
            for size in range(min(len(tail), len(current_tokens)), 1, -1):
                if tail[-size:] == current_tokens[:size]:
                    overlap = size
                    break
            # Tek sözcüklük önceki satırın devamı.
            if not overlap and len(previous_tokens) == 1 and current_tokens[:1] == previous_tokens:
                overlap = 1
            if overlap:
                cue = remove_first_words(cue, overlap)
                if not cue:
                    continue
                added_tokens = current_tokens[overlap:]
        result.append(cue)
        tail = (tail + added_tokens)[-50:]
    return result


def inspect_video(url: str) -> tuple[dict | None, str]:
    command = [
        "yt-dlp", "--dump-single-json", "--no-warnings", "--no-progress",
        "--no-playlist", "--skip-download", url,
    ]
    code, output = run_command(command, timeout=240)
    if code != 0:
        return None, output
    info = parse_json_output(output)
    if not info:
        return None, "yt-dlp video bilgilerini JSON olarak okuyamadı.\n" + output[-3000:]
    return info, ""


def download_selected_track(url: str, track_type: str, language_code: str, video_dir: Path) -> tuple[int, str]:
    command = [
        "yt-dlp", "--no-warnings", "--no-progress", "--no-playlist", "--skip-download",
        "--sub-langs", "^" + re.escape(language_code) + "$",
        "--sub-format", "vtt/best",
        "-P", str(video_dir),
        "-o", "%(title).100B [%(id)s].%(ext)s",
    ]
    command.append("--write-subs" if track_type == "normal" else "--write-auto-subs")
    command.append(url)
    return run_command(command, timeout=600)


def write_text_atomic(path: Path, content: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def publish_to_downloads(session_dir: Path, files: tuple[Path, Path, Path]) -> None:
    """En güncel çıktıları Android İndirilenler ana dizinine sabit adlarla kopyala."""
    if not can_write(DOWNLOADS):
        print("  UYARI: İndirilenler ana klasörüne kopyalanamadı; oturum klasöründeki dosyalar duruyor.")
        return
    names = ("TUM_ALTYAZILAR.txt", "RAPOR.txt", "DERS_ALTYAZILARI.zip")
    copied: list[Path] = []
    for source, name in zip(files, names):
        destination = DOWNLOADS / name
        temporary = DOWNLOADS / (name + ".tmp")
        try:
            shutil.copy2(source, temporary)
            os.replace(temporary, destination)
            copied.append(destination)
        except OSError as exc:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            print(f"  UYARI: {name} ana klasöre kopyalanamadı: {exc}")

    # Android medya tarayıcısına dosyaları bildir; desteklenmeyen cihazlarda
    # kopyalama yine de başarılıdır ve Dosyalar uygulaması klasörü yenileyebilir.
    if shutil.which("am"):
        for path in copied:
            if path.suffix.lower() == ".txt":
                run_command([
                    "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                    "-d", path.resolve().as_uri(),
                ], timeout=15)
    if copied:
        print("  ANA İNDİRİLENLER KLASÖRÜNE KOPYALANDI:")
        for path in copied:
            print("   •", path.name)


def update_exports(session_dir: Path, records: list[dict], created_at: str) -> tuple[Path, Path, Path]:
    transcript_files = sorted(
        path for path in session_dir.glob("Video_*/*.txt")
        if path.name != "INDIRME_HATASI.txt"
    )
    combined = session_dir / "TUM_ALTYAZILAR.txt"
    sections = [
        "DERS VİDEOLARI – TÜRKÇE ALTYAZI METİNLERİ",
        f"Oturum: {created_at}",
        "Her video için yalnızca tek bir Türkçe altyazı izi seçilmiştir.",
    ]
    for txt in transcript_files:
        sections.extend([
            "",
            "=" * 78,
            f"DOSYA: {txt.relative_to(session_dir)}",
            "=" * 78,
            "",
            txt.read_text(encoding="utf-8", errors="replace").strip(),
        ])
    write_text_atomic(combined, "\n".join(sections).strip() + "\n")

    report_lines = [
        "DERS ALTYAZISI İNDİRME RAPORU",
        f"Oturum: {created_at}",
        "",
        "SEÇİM KURALI: Normal Türkçe altyazı öncelikli; yoksa otomatik Türkçe.",
        "İngilizce ve diğer diller indirilmez. Video dosyası indirilmez.",
        "",
    ]
    for number, item in enumerate(records, 1):
        report_lines.extend([
            f"{number}. {item.get('status', 'BİLGİ')}",
            f"   Video: {item.get('title', 'Bilinmiyor')}",
            f"   Video ID: {item.get('id', '-')}",
            f"   Bağlantı: {item.get('url', '-')}",
            f"   Altyazı: {item.get('track_label', '-')}",
            f"   Dosya: {item.get('file', '-')}",
            f"   Not: {item.get('message', '-')}",
            "",
        ])
    report_lines.extend([
        f"İşlenen video bağlantısı: {len(records)}",
        f"Oluşturulan metin dosyası: {len(transcript_files)}",
        "",
        "Not: Normal altyazılar da yazım/ifade hataları içerebilir. Otomatik altyazı",
        "konuşma tanıma hatalarına açıktır; önemli terimler kaynak videoyla doğrulanmalıdır.",
    ])
    report_path = session_dir / "RAPOR.txt"
    write_text_atomic(report_path, "\n".join(report_lines) + "\n")

    zip_path = session_dir / "DERS_ALTYAZILARI.zip"
    temp_zip = session_dir / "DERS_ALTYAZILARI.tmp.zip"
    with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(session_dir.rglob("*")):
            if path.is_file() and path not in {zip_path, temp_zip} and not path.name.endswith(".tmp"):
                archive.write(path, arcname=path.relative_to(session_dir))
    temp_zip.replace(zip_path)
    publish_to_downloads(session_dir, (combined, report_path, zip_path))
    return combined, report_path, zip_path


def process_video(
    url: str,
    index: int,
    session_dir: Path,
    records: list[dict],
    processed_ids: set[str],
) -> None:
    print(f"\n[{index}] Video bilgisi ve Türkçe altyazı kontrol ediliyor...")
    info, error = inspect_video(url)
    if info is None:
        records.append({
            "status": "HATA – VİDEO BİLGİSİ ALINAMADI",
            "url": url,
            "message": error[-1200:].replace("\n", " "),
        })
        print("  Video bilgisi alınamadı. Ayrıntı RAPOR.txt dosyasına yazıldı.")
        return

    video_id = str(info.get("id") or f"video_{index:02d}")
    title = str(info.get("title") or "YouTube Dersi")
    if video_id in processed_ids:
        print("  Bu video bu oturumda daha önce işlendi; tekrar indirmiyorum.")
        return
    primary_track = select_turkish_track(info)
    if not primary_track:
        records.append({
            "status": "TÜRKÇE ALTYAZI BULUNAMADI",
            "title": title,
            "id": video_id,
            "url": url,
            "message": "Videoda erişilebilir normal veya otomatik Türkçe altyazı izi yok. Başka dil indirilmedi.",
        })
        print("  Bu videoda erişilebilir Türkçe altyazı yok. Başka dil indirmedim.")
        return

    # Normal/yükleyici altyazısı varsa önce onu dene. İndirme veya metin okuma
    # başarısız olursa yalnızca o zaman otomatik Türkçe izine bir kez düş.
    attempts = [primary_track]
    if primary_track[0] == "normal":
        automatic_track = select_turkish_track({
            "automatic_captions": info.get("automatic_captions") or {}
        })
        if automatic_track and automatic_track not in attempts:
            attempts.append(automatic_track)

    folder_name = f"Video_{index:02d} - {safe_name(title, 48)} [{safe_name(video_id, 24)}]"
    video_dir = session_dir / folder_name
    video_dir.mkdir(parents=True, exist_ok=True)

    chosen: Path | None = None
    transcript = ""
    cleaned_cues: list[str] = []
    selected_track: tuple[str, str] | None = None
    last_output = ""

    for attempt_number, (track_type, language_code) in enumerate(attempts, 1):
        if attempt_number > 1:
            print("  Normal Türkçe altyazı alınamadı; otomatik Türkçe yedek deneniyor...")
            for old_file in video_dir.rglob("*"):
                if old_file.is_file() and old_file.suffix.lower() in SUPPORTED_SUBTITLE_EXTS:
                    try:
                        old_file.unlink()
                    except OSError:
                        pass

        track_label = f"{track_type.upper()} Türkçe ({language_code})"
        print(f"  Seçilen iz: {track_label}")
        print("  Yalnızca bu altyazı indiriliyor; video indirilmiyor...")
        code, output = download_selected_track(url, track_type, language_code, video_dir)
        last_output = output
        subtitle_files = sorted(
            p for p in video_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in SUPPORTED_SUBTITLE_EXTS
        )
        if not subtitle_files:
            continue

        # Dil filtresi bir iz istemiş olsa da beklenmedik ek dosyaları birleştirme.
        preferred = sorted(
            subtitle_files,
            key=lambda p: (
                0 if f".{language_code}." in p.name else 1,
                0 if p.suffix.lower() == ".vtt" else 1,
                p.name,
            ),
        )
        candidate = preferred[0]
        cues = read_caption_cues(candidate)
        candidate_cues = deduplicate_cues(cues, track_type == "otomatik")
        candidate_text = "\n".join(candidate_cues).strip()
        if candidate_text:
            chosen = candidate
            transcript = candidate_text
            cleaned_cues = candidate_cues
            selected_track = (track_type, language_code)
            for extra in preferred[1:]:
                try:
                    extra.unlink()
                except OSError:
                    pass
            break

        # Boş/okunamayan normal altyazı varsa otomatik iz için ikinci şans ver.
        last_output = (output or "") + "\nAltyazı dosyası geldi ancak metin çıkarılamadı."

    if chosen is None or selected_track is None:
        detail = last_output[-1800:].strip() or "Türkçe altyazı dosyası alınamadı veya okunamadı."
        (video_dir / "INDIRME_HATASI.txt").write_text(detail + "\n", encoding="utf-8")
        records.append({
            "status": "TÜRKÇE ALTYAZI İNDİRİLEMEDİ / OKUNAMADI",
            "title": title,
            "id": video_id,
            "url": url,
            "message": detail.replace("\n", " "),
        })
        print("  Türkçe altyazı indirilemedi/okunamadı. Ayrıntı rapora yazıldı.")
        return

    processed_ids.add(video_id)  # Yalnızca başarılı video "işlendi" sayılır.
    track_type, language_code = selected_track
    track_label = f"{track_type.upper()} Türkçe ({language_code})"
    text_path = chosen.with_suffix(".txt")
    write_text_atomic(text_path, transcript + "\n")
    message = f"Tek Türkçe iz alındı; {len(cleaned_cues)} altyazı satırı metne dönüştürüldü."
    records.append({
        "status": "BAŞARILI",
        "title": title,
        "id": video_id,
        "url": url,
        "track_label": track_label,
        "file": str(chosen.relative_to(session_dir)),
        "message": message,
    })
    print(f"  TAMAM: {chosen.name}")
    print(f"  METİN: {text_path.name}")
    print(f"  Satır sayısı: {len(cleaned_cues)}")


def main() -> int:
    print("\n====================================================")
    print("       DERS ALTYAZISI İNDİRİCİ – GELİŞTİRİLMİŞ")
    print("====================================================")
    if shutil.which("yt-dlp") is None:
        print("yt-dlp bulunamadı. Termux'ta şu komutu çalıştır:")
        print("  pkg install python-yt-dlp -y")
        return 1

    root = choose_download_root()
    if root is None:
        return 1

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = root / f"Ders_{stamp}"
    session_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    processed_ids: set[str] = set()
    processed_urls: set[str] = set()
    index = 0
    created_at = now_text()

    print("\nKULLANIM:")
    print("  • YouTube bağlantısını yapıştır ve Enter'a bas: hemen işlenir.")
    print("  • Başka bağlantı varsa sırayla yapıştır.")
    print("  • İşin bitince Q yazıp Enter'a bas: ZIP ve rapor son kez hazırlanır.")
    print("\nALTYAZI SEÇİMİ:")
    print("  1) Normal/yükleyici Türkçe altyazısı önceliklidir.")
    print("  2) Yoksa otomatik Türkçe altyazısı alınır.")
    print("  3) İngilizce/başka dil ve alternatif altyazı kopyaları alınmaz.")
    print("\nKAYIT YERİ:", session_dir)
    print("Telefon: Dosyalar > İndirilenler (en güncel TXT/ZIP burada da olacak).\n")

    while True:
        try:
            line = input("YouTube bağlantısı (bitir: Q): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nOturum kapatılıyor; indirilmiş dosyalar korunacak.")
            break

        if not line:
            continue
        if line.casefold() in {"q", "quit", "exit", "çık", "çıkış"}:
            break

        url = extract_url(line)
        if not url:
            print("Geçerli bir YouTube bağlantısı bulamadım. Yeniden dene veya Q yaz.\n")
            continue
        if url in processed_urls:
            print("Bu bağlantı bu oturumda zaten işlendi; tekrar indirmiyorum.\n")
            continue
        # Aynı videonun farklı URL parametreleriyle tekrar eklenmesini de engelle.
        index += 1
        successful_before = len(processed_ids)
        process_video(url, index, session_dir, records, processed_ids)
        if len(processed_ids) > successful_before:
            processed_urls.add(url)

        combined, report_path, zip_path = update_exports(session_dir, records, created_at)
        print("  Güncel dosyalar telefonun İndirilenler klasörüne kaydedildi.")
        print("  Birleşik metin:", combined.name)
        print("  ZIP:", zip_path.name)
        print()

    if records:
        combined, report_path, zip_path = update_exports(session_dir, records, created_at)
        successful = sum(1 for item in records if item.get("status") == "BAŞARILI")
        print("\n================ OTURUM TAMAMLANDI ================")
        print(f"İşlenen video: {len(records)} | Metni hazır ders: {successful}")
        print("Birleşik altyazı:", combined)
        print("Rapor:", report_path)
        print("ZIP:", zip_path)
        print("\nEn güncel dosyalar ayrıca doğrudan Android İndirilenler ana klasöründe.")
        print("Arşiv klasörü:", session_dir)
    else:
        print("Bu oturumda video işlenmedi. İndirme klasörü:", session_dir)
    print("\nNot: Otomatik altyazılar konuşma tanıma hataları içerebilir.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())