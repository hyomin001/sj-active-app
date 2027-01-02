# -*- coding: utf-8 -*-
"""RunEveryDay v3.4.1 — 경로 리플레이 영상 길이(00:03) 버그 수정 검증.

· 상수: APP_VERSION == "3.4.1", README·constants 변경 이력
· utils/replay.py REPLAY_JS 소스 계약
  - startRecording(): rec.start() (timeslice 없음) · videoBitsPerSecond 4000000
  - 녹화 시작/종료 시각(R.startedAt / R.stopAt)을 재고, onstop에서 Blob을
    fixRecordedDuration(bytes, mime, elapsed)로 다시 쓴 뒤 다운로드
  - MP4: fMP4(moof/mdat 여러 개) → 표준 flat MP4(stbl 샘플 표 재구성) · flat이면
    mvhd/tkhd/mdhd/mehd duration을 실제 경과 시간으로 보정 · 실패 시 mehd 추가 최후 수단
  - WebM: EBML Segment/Info/Duration 유지·갱신(없으면 삽입 + SeekHead/Cues 위치 보정)
· 실제 JS 동작 검증 (Playwright+Chromium이 있으면):
  - 파이썬으로 만든 2조각 fMP4 픽스처 → flat MP4로 평탄화: moof/mvex 없음,
    stts 합·stss 키프레임·stsz 개수·stsc·stco·mvhd/tkhd/mdhd duration·mdat 바이트 확인
  - 헤더 duration이 3초로 망가진 flat MP4 → 경과 시간(2초)으로 보정
  - fMP4 최후 수단 패치(mehd 추가)
  - Duration이 없는 WebM → Info에 Duration 삽입, Info/Segment 크기·SeekHead/Cues 위치 보정
  - Duration(float32)이 있는 WebM → 길이 그대로 두고 값만 갱신
· 브라우저가 없는 환경에서는 JS 실행 테스트만 건너뛰고 소스·상수 검증은 항상 돈다.
"""
from __future__ import annotations

import base64
import os
import pathlib
import shutil
import struct

import pytest

from utils import replay
from utils.constants import APP_VERSION

ROOT = pathlib.Path(__file__).resolve().parents[1]


# ============================================================================ 상수·문서
def test_version_is_v341_and_changelog():
    assert APP_VERSION == "3.4.1"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "v3.4.1" in readme
    assert "00:03" in readme and "flat MP4" in readme
    const_src = (ROOT / "utils" / "constants.py").read_text(encoding="utf-8")
    assert 'APP_VERSION = "3.4.1"' in const_src
    assert "v3.4.1" in const_src


# ============================================================================ JS 소스 계약
def _rec_body() -> str:
    js = replay.REPLAY_JS
    return js.split("function startRecording(){")[1].split("function cancel(){")[0]


def test_start_recording_no_timeslice_and_4mbps():
    js = replay.REPLAY_JS
    rec = _rec_body()
    assert "videoBitsPerSecond: 4000000" in js
    assert "videoBitsPerSecond: 8000000" not in js
    assert "rec.start();" in rec
    assert "rec.start(200)" not in js               # timeslice 제거
    assert "fixRecordedDuration(bytes, R.mime, elapsed)" in rec
    assert "rawBlob.arrayBuffer()" in rec and "FileReader" in rec   # 구형 브라우저 대체 경로
    assert "R.startedAt = nowMs();" in rec
    assert "R.stopAt = nowMs();" in js               # 유지(hold) 끝나고 stop 호출 직전 시각
    assert "elapsed = (R.stopAt && R.stopAt > R.startedAt)" in rec
    assert "new Blob([fixed], {type: mimeOut})" in rec
    # 녹화 중 저장/취소 흐름은 그대로
    assert "if (wasAborted || !R.chunks.length)" in rec
    assert "status('✅ 영상 저장 완료 · ' + name)" in rec


def test_engine_carries_mp4_and_webm_duration_fixers():
    js = replay.REPLAY_JS
    for fn in ("function fixRecordedDuration(", "function sniffContainer(", "function mp4Flatten(",
               "function mp4PatchFlatDurations(", "function mp4PatchFmp4Durations(",
               "function webmPatchDuration(", "function mp4Boxes(", "function mp4WriteField(",
               "function mp4WriteDur(", "function mp4TkhdField(", "function writeEbmlSize("):
        assert fn in js, fn
    # MP4 상자 종류와 WebM EBML Duration(0x4489)
    for needle in ("'moof'", "'trun'", "'tfhd'", "'tfdt'", "'tfdt'", "'trex'", "'mvex'", "'mehd'",
                   "'mvhd'", "'tkhd'", "'mdhd'", "'stts'", "'stss'", "'stsz'", "'stsc'", "'stco'",
                   "'ctts'", "'stsd'", "0x1549A966", "0x4489", "0x18538067", "0x114D9B74", "0x1C53BB6B"):
        assert needle in js, needle
    # 공개 API로도 노출
    tail = js.split("return {mount: mount")[1]
    for name in ("fixRecordedDuration", "mp4Flatten", "mp4PatchFlatDurations",
                 "webmPatchDuration", "sniffContainer"):
        assert name in tail, name


# ============================================================================ 파이썬 MP4 픽스처·검증 도구
def _box(typ: str, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), typ.encode("latin1")) + payload


def _full(typ: str, version: int, flags: int, payload: bytes) -> bytes:
    return _box(typ, struct.pack(">I", (version << 24) | flags) + payload)


def _mvhd(ts: int, dur: int) -> bytes:
    return _full("mvhd", 0, 0, struct.pack(">IIII", 0, 0, ts, dur) + bytes(80))


def _tkhd(track_id: int, dur: int) -> bytes:
    body = struct.pack(">IIII", 0, 0, track_id, 0) + struct.pack(">I", dur) + bytes(8) + \
        struct.pack(">hhhH", 0, 0, 0, 0) + bytes(36) + struct.pack(">II", 0, 0)
    return _full("tkhd", 0, 3, body)


def _mdhd(ts: int, dur: int) -> bytes:
    return _full("mdhd", 0, 0, struct.pack(">IIII", 0, 0, ts, dur) + struct.pack(">HH", 0x55C4, 0))


def _stbl_dummy() -> bytes:
    stsd = _full("stsd", 0, 0, struct.pack(">I", 1) + _box("avc1", bytes(78)))
    return _box("stbl", stsd + _full("stts", 0, 0, struct.pack(">I", 0)) +
                _full("stsc", 0, 0, struct.pack(">I", 0)) +
                _full("stsz", 0, 0, struct.pack(">II", 0, 0)) +
                _full("stco", 0, 0, struct.pack(">I", 0)))


def _ftyp() -> bytes:
    return _box("ftyp", b"isom" + struct.pack(">I", 0x200) + b"isommp41")


MEDIA_TS = 30000
MOVIE_TS = 1000
SAMPLE_DUR = 1000          # 30000분의 1 → 1/30초


def _make_fmp4(n_frags: int = 2, per_frag: int = 30) -> bytes:
    """2조각 fMP4 — 헤더 duration은 3초로 망가져 있고, 실제 샘플은 2초(60프레임)."""
    trak = _box("trak", _tkhd(1, 3000) +
                _box("mdia", _mdhd(MEDIA_TS, 90000) +
                     _full("hdlr", 0, 0, bytes(4) + b"vide" + bytes(12)) +
                     _box("minf", _box("vmhd", b"\x00" * 12) +
                          _box("dinf", _full("dref", 0, 0, struct.pack(">I", 0))) + _stbl_dummy())))
    trex = _full("trex", 0, 0, struct.pack(">IIIII", 1, 1, 0, 0, 0x01010000))
    moov = _box("moov", _mvhd(MOVIE_TS, 3000) + trak + _box("mvex", trex))
    out = _ftyp() + moov
    sample_bytes = b""
    for f in range(n_frags):
        # 이 조각의 moof 크기를 먼저 계산해야 data_offset을 알 수 있다 → 크기 고정으로 2-pass
        sizes = [10 + ((f * per_frag + k) % 5) for k in range(per_frag)]
        durs = [SAMPLE_DUR] * per_frag
        def build_moof(data_off: int) -> bytes:
            tfhd = _full("tfhd", 0, 0x020020, struct.pack(">II", 1, 0x01010000))
            tfdt = _full("tfdt", 1, 0, struct.pack(">Q", f * per_frag * SAMPLE_DUR))
            samples = b""
            for k in range(per_frag):
                flags = 0x02000000 if k == 0 else 0x01010000
                samples += struct.pack(">III", durs[k], sizes[k], flags)
            trun = _full("trun", 1, 0x000705,
                         struct.pack(">IiI", per_frag, data_off, 0x02000000) + samples)
            traf = _box("traf", tfhd + tfdt + trun)
            return _box("moof", _full("mfhd", 0, 0, struct.pack(">I", f + 1)) + traf)
        probe = build_moof(0)
        moof = build_moof(len(probe) + 8)
        assert len(moof) == len(probe)
        payload = b"".join(bytes([(f * 40 + k) % 256]) * sizes[k] for k in range(per_frag))
        sample_bytes += payload
        out += moof + _box("mdat", payload)
    return out


def _top_boxes(data: bytes):
    out = []
    i = 0
    while i + 8 <= len(data):
        size, typ = struct.unpack(">I4s", data[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", data[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = len(data) - i
        out.append((typ.decode("latin1"), i, size, hdr))
        i += size
    return out


def _children(data: bytes, box):
    typ, i, size, hdr = box
    return _top_boxes(data[i + hdr:i + size])


def _child(data: bytes, box, typ):
    # 자식은 부모 데이터 구간 안에서 찾는다
    _, i, size, hdr = box
    start = i + hdr
    for t, o, sz, h in _top_boxes(data[start:i + size]):
        if t == typ:
            return (t, start + o, sz, h)
    return None


def _child_bytes(data: bytes, box) -> bytes:
    _, i, size, _ = box
    return data[i:i + size]


def _mp4_durations(data: bytes):
    top = _top_boxes(data)
    moov = next(b for b in top if b[0] == "moov")
    mvhd = _child(data, moov, "mvhd")
    trak = _child(data, moov, "trak")
    tkhd = _child(data, trak, "tkhd")
    mdia = _child(data, trak, "mdia")
    mdhd = _child(data, mdia, "mdhd")
    res = {}
    for name, b in (("mvhd", mvhd), ("tkhd", tkhd), ("mdhd", mdhd)):
        _, i, sz, hdr = b
        p = i + hdr
        v = data[p]
        if name == "mvhd" or name == "mdhd":
            if v == 1:
                ts, dur = struct.unpack(">IQ", data[p + 20:p + 32])
            else:
                ts, dur = struct.unpack(">II", data[p + 12:p + 20])
            res[name] = {"version": v, "timescale": ts, "duration": dur}
        else:   # tkhd
            dur = struct.unpack(">Q", data[p + 28:p + 36])[0] if v == 1 else struct.unpack(">I", data[p + 20:p + 24])[0]
            res[name] = {"version": v, "duration": dur}
    return res, top, moov, trak, mdia


def _stbl_tables(data: bytes):
    top = _top_boxes(data)
    moov = next(b for b in top if b[0] == "moov")
    trak = _child(data, moov, "trak")
    mdia = _child(data, trak, "mdia")
    minf = _child(data, mdia, "minf")
    stbl = _child(data, minf, "stbl")
    out = {}
    _, si, ssz, shdr = stbl
    start = si + shdr
    for t, o, sz, h in _top_boxes(data[start:si + ssz]):
        out[t] = (start + o, sz, h)
    return out, stbl


def _parse_stts(data: bytes, stbl_tbl) -> int:
    off, sz, hdr = stbl_tbl["stts"]
    n = struct.unpack(">I", data[off + hdr + 4:off + hdr + 8])[0]
    total = 0
    for e in range(n):
        c, d = struct.unpack(">II", data[off + hdr + 8 + e * 8:off + hdr + 16 + e * 8])
        total += c * d
    return total


def _parse_stss(data: bytes, stbl_tbl):
    if "stss" not in stbl_tbl:
        return None
    off, sz, hdr = stbl_tbl["stss"]
    n = struct.unpack(">I", data[off + hdr + 4:off + hdr + 8])[0]
    return list(struct.unpack(">" + "I" * n, data[off + hdr + 8:off + hdr + 8 + 4 * n]))


def _parse_stsz(data: bytes, stbl_tbl):
    off, sz, hdr = stbl_tbl["stsz"]
    ss, n = struct.unpack(">II", data[off + hdr + 4:off + hdr + 12])
    sizes = list(struct.unpack(">" + "I" * n, data[off + hdr + 12:off + hdr + 12 + 4 * n]))
    return ss, sizes


# ============================================================================ WebM EBML 픽스처·검증 도구
def _vint_size(n: int) -> bytes:
    for width in range(1, 9):
        if n < (1 << (7 * width)) - 1:
            b = bytearray(width)
            v = n
            for k in range(width - 1, -1, -1):
                b[k] = v & 0xFF
                v >>= 8
            b[0] |= 0x80 >> (width - 1)
            return bytes(b)
    raise ValueError("too large")


def _ebml(id_bytes: bytes, payload: bytes) -> bytes:
    return id_bytes + _vint_size(len(payload)) + payload


def _ebml_uint(id_bytes: bytes, value: int, width: int = 4) -> bytes:
    return _ebml(id_bytes, value.to_bytes(width, "big"))


def _make_webm(with_duration: bool = False, duration_val: float = 1.0) -> bytes:
    ebml_hdr = _ebml(b"\x1a\x45\xdf\xa3", _ebml(b"\x42\x86", b"\x81\x01") + _ebml(b"\x42\x82", b"webm"))
    scale = _ebml_uint(b"\x2a\xd7\xb1", 1000000, 3)
    mux = _ebml(b"\x4d\x80", b"test")
    write = _ebml(b"\x57\x41", b"test")
    dur = b""
    if with_duration:
        dur = _ebml(b"\x44\x89", struct.pack(">f", duration_val))
    info_payload = scale + dur + mux + write
    traks = _ebml(b"\x16\x54\xae\x6b", b"")
    cluster = _ebml(b"\x1f\x43\xb6\x75", _ebml(b"\xe7", b"\x81\x00"))   # Timecode 0
    # Cues는 클러스터 위치를 4바이트 uint로 가리킨다
    # SeekHead: Info·Cluster 위치를 4바이트 uint로
    def seek(target_id: bytes, pos: int) -> bytes:
        return _ebml(b"\x4d\xbb", _ebml(b"\x53\xab", target_id) + _ebml_uint(b"\x53\xac", pos, 4))
    def cues(cluster_pos: int) -> bytes:
        tp = _ebml(b"\xb7", _ebml_uint(b"\xf7", 1, 1) + _ebml_uint(b"\xf1", cluster_pos, 4))
        return _ebml(b"\x1c\x53\xbb\x6b", _ebml(b"\xbb", _ebml_uint(b"\xb3", 0, 1) + tp))
    # 2-pass: 길이 고정(4바이트 위치)으로 크기 먼저 잡는다
    seek_payload_len = len(seek(b"\x1c\x53\xbb\x6b", 0)) + len(seek(b"\x1f\x43\xb6\x75", 0))
    seek_head_len = len(b"\x11\x4d\x9b\x74") + len(_vint_size(seek_payload_len)) + seek_payload_len
    info = _ebml(b"\x15\x49\xa9\x66", info_payload)
    tracks = traks
    cluster_pos = seek_head_len + len(info) + len(tracks)
    cues_pos = cluster_pos + len(cluster)
    seek_head = _ebml(b"\x11\x4d\x9b\x74", seek(b"\x1c\x53\xbb\x6b", cues_pos) + seek(b"\x1f\x43\xb6\x75", cluster_pos))
    assert len(seek_head) == seek_head_len
    cues_el = cues(cluster_pos)
    seg_payload = seek_head + info + tracks + cluster + cues_el
    segment = b"\x18\x53\x80\x67" + _vint_size(len(seg_payload)) + seg_payload
    return ebml_hdr + segment


def _ebml_read_vint(data: bytes, i: int, keep_id: bool = False):
    f = data[i]
    mask, ln = 0x80, 1
    while ln <= 8 and not (f & mask):
        mask >>= 1
        ln += 1
    v = f if keep_id else (f & (mask - 1))
    for k in range(1, ln):
        v = (v << 8) | data[i + k]
    return v, ln


def _ebml_scan(data: bytes, start: int, end: int):
    out = []
    i = start
    while i + 2 <= end:
        idv, il = _ebml_read_vint(data, i, True)
        sz, sl = _ebml_read_vint(data, i + il)
        unknown = sz == (1 << (7 * sl)) - 1
        hdr = il + sl
        ds = i + hdr
        de = end if unknown else ds + sz
        out.append({"id": idv, "pos": i, "id_len": il, "size_len": sl, "size": sz, "unknown": unknown, "ds": ds, "de": de})
        if unknown:
            break
        i = de
    return out


# ============================================================================ JS 실행 (Chromium)
def _find_chrome():
    for cand in (os.environ.get("RUNDAY_CHROME_BIN"), os.environ.get("CHROME_BIN"),
                 "/workspace/tools/chrome/chrome-headless-shell"):
        if cand and os.path.exists(cand):
            return cand
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome-headless-shell"):
        pth = shutil.which(name)
        if pth:
            return pth
    return None


@pytest.fixture(scope="module")
def browser_page():
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # pragma: no cover
        pytest.skip(f"playwright 없음 — JS 실행 검증 생략 ({e})")
    pw = sync_playwright().start()
    exe = _find_chrome()
    browser = None
    err = None
    for kwargs in ([{"executable_path": exe, "args": ["--no-sandbox"]}] if exe else []) + [{"args": ["--no-sandbox"]}, {}]:
        try:
            browser = pw.chromium.launch(**kwargs)
            break
        except Exception as e:  # pragma: no cover
            err = e
    if browser is None:  # pragma: no cover
        pw.stop()
        pytest.skip(f"헤드리스 브라우저 없음 — JS 실행 검증 생략 ({err})")
    page = browser.new_page()
    page.goto("about:blank")
    ok = page.evaluate(
        "(js) => { try { window.__api = (new Function(js))(); return true; } catch (e) { return String(e && e.stack || e); } }",
        replay.REPLAY_JS)
    assert ok is True, ok
    yield page
    browser.close()
    pw.stop()


def _run_js(page, data: bytes, *, mime: str = "video/mp4", elapsed: int = 2000, fn: str = "fix") -> bytes:
    res = page.evaluate(
        """(args) => {
            const api = window.__api;
            const bin = Uint8Array.from(atob(args.b64), c => c.charCodeAt(0));
            let out;
            if (args.fn === 'fix') out = api.fixRecordedDuration(bin, args.mime, args.elapsed);
            else if (args.fn === 'fmp4fallback') out = api.mp4PatchFmp4Durations(bin, args.elapsed);
            else if (args.fn === 'webm') out = api.webmPatchDuration(bin, args.elapsed);
            else if (args.fn === 'flatten') out = api.mp4Flatten(bin, args.elapsed);
            let s = ''; const CH = 0x8000;
            for (let i = 0; i < out.length; i += CH) s += String.fromCharCode.apply(null, out.subarray(i, i + CH));
            return {b64: btoa(s), size: out.length};
        }""",
        {"b64": base64.b64encode(data).decode(), "mime": mime, "elapsed": elapsed, "fn": fn},
    )
    return base64.b64decode(res["b64"])


# ---------------------------------------------------------------------------- MP4
def test_js_flattens_fmp4_to_standard_mp4(browser_page):
    src = _make_fmp4()
    assert len([b for b in _top_boxes(src) if b[0] == "moof"]) == 2
    out = _run_js(browser_page, src, mime="video/mp4", elapsed=2000)
    tops = _top_boxes(out)
    types = [b[0] for b in tops]
    assert types == ["ftyp", "moov", "mdat"]        # moof·mvex·mfra 없음 = flat MP4
    assert "moof" not in types
    # moov 안에 mvex가 없다
    moov = next(b for b in tops if b[0] == "moov")
    assert _child(out, moov, "mvex") is None
    # duration: mvhd/tkhd 2.000초, mdhd 60000틱(2초)
    d, *_ = _mp4_durations(out)
    assert d["mvhd"]["duration"] == 2000 and d["mvhd"]["timescale"] == MOVIE_TS
    assert d["tkhd"]["duration"] == 2000
    assert d["mdhd"]["duration"] == 60000 and d["mdhd"]["timescale"] == MEDIA_TS
    # 샘플 표 재구성: 60샘플, stts 합 60000틱, 키프레임 [1, 31], stsz 60개
    tbl, _ = _stbl_tables(out)
    for t in ("stts", "stss", "stsc", "stsz", "stco", "stsd"):
        assert t in tbl, t
    assert _parse_stts(out, tbl) == 60000
    assert _parse_stss(out, tbl) == [1, 31]
    ss, sizes = _parse_stsz(out, tbl)
    assert ss == 0 and len(sizes) == 60
    assert all(s >= 10 for s in sizes)
    # stco는 mdat 페이로드 시작을 가리킨다
    stco_off, stco_sz, stco_hdr = tbl["stco"]
    chunk_off = struct.unpack(">I", out[stco_off + stco_hdr + 8:stco_off + stco_hdr + 12])[0]
    mdat = next(b for b in tops if b[0] == "mdat")
    assert chunk_off == mdat[1] + mdat[3]
    # mdat 바이트가 원본 샘플을 그대로 담는다
    src_mdats = b"".join(_child_bytes(src, b) [8:] for b in _top_boxes(src) if b[0] == "mdat")
    out_mdat = out[mdat[1] + mdat[3]:mdat[1] + mdat[2]]
    assert out_mdat == src_mdats


def test_js_patches_broken_flat_mp4_duration(browser_page):
    flat = _run_js(browser_page, _make_fmp4(), mime="video/mp4", elapsed=2000)
    # 헤더 duration을 3초(빠진 것처럼)로 망가뜨린다
    bad = bytearray(flat)
    _, tops, moov, trak, mdia = _mp4_durations(bytes(bad))
    mvhd = _child(bytes(bad), moov, "mvhd")
    tkhd = _child(bytes(bad), trak, "tkhd")
    mdhd = _child(bytes(bad), mdia, "mdhd")
    struct.pack_into(">I", bad, mvhd[1] + mvhd[3] + 16, 3000)
    struct.pack_into(">I", bad, tkhd[1] + tkhd[3] + 20, 3000)
    struct.pack_into(">I", bad, mdhd[1] + mdhd[3] + 16, MEDIA_TS * 3)
    bad_d, *_ = _mp4_durations(bytes(bad))
    assert bad_d["mvhd"]["duration"] == 3000 and bad_d["mdhd"]["duration"] == MEDIA_TS * 3
    fixed = _run_js(browser_page, bytes(bad), mime="video/mp4", elapsed=2000)
    fd, *_ = _mp4_durations(fixed)
    assert fd["mvhd"]["duration"] == 2000
    assert fd["tkhd"]["duration"] == 2000
    assert fd["mdhd"]["duration"] == 60000
    assert len(fixed) == len(bad)                   # 길이는 그대로, 헤더 값만 보정


def test_js_fmp4_fallback_adds_mehd_and_patches_durations(browser_page):
    src = _make_fmp4()
    out = _run_js(browser_page, src, mime="video/mp4", elapsed=2000, fn="fmp4fallback")
    tops = _top_boxes(out)
    moov = next(b for b in tops if b[0] == "moov")
    mvex = _child(out, moov, "mvex")
    assert mvex is not None
    mehd = _child(out, mvex, "mehd")
    assert mehd is not None
    _, i, sz, hdr = mehd
    frag_dur = struct.unpack(">I", out[i + hdr + 4:i + hdr + 8])[0]
    assert frag_dur == 2000
    d, *_ = _mp4_durations(out)
    assert d["mvhd"]["duration"] == 2000
    assert d["tkhd"]["duration"] == 2000
    assert d["mdhd"]["duration"] == MEDIA_TS * 2
    # moof 조각은 그대로 남아 있다(최후 수단 경로)
    assert any(b[0] == "moof" for b in tops)


def test_js_flat_mp4_keeps_existing_valid_duration_when_no_elapsed(browser_page):
    flat = _run_js(browser_page, _make_fmp4(), mime="video/mp4", elapsed=2000)
    out = _run_js(browser_page, flat, mime="video/mp4", elapsed=0)
    fd, *_ = _mp4_durations(out)
    # elapsed를 모르면 stts 합(2초)으로 계산한다
    assert fd["mvhd"]["duration"] == 2000
    assert fd["mdhd"]["duration"] == 60000


# ---------------------------------------------------------------------------- WebM
def test_js_webm_inserts_duration_and_fixes_positions(browser_page):
    src = _make_webm(with_duration=False)
    out = _run_js(browser_page, src, mime="video/webm", elapsed=1500)
    assert len(out) == len(src) + 11                # float64 Duration(11바이트) 삽입
    state = _webm_state(out)
    old_state = _webm_state(src)
    assert state["segment_size"] == len(out) - state["seg_ds"]
    assert state["info"]["duration"] == pytest.approx(1500.0)
    assert state["info_size"] == old_state["info_size"] + 11
    # SeekHead·Cues의 위치가 +11 보정되어 실제 Cluster를 가리킨다
    assert state["seek"]["cluster"] == state["cluster_pos"] == old_state["cluster_pos"] + 11
    assert state["seek"]["cues"] == state["cues_pos"] == old_state["cues_pos"] + 11
    assert state["cue_cluster_pos"] == state["cluster_pos"]
    assert state["cluster_id_at_pos"] == 0x1F43B675
    assert state["cues_id_at_pos"] == 0x1C53BB6B


def test_js_webm_updates_existing_duration_in_place(browser_page):
    src = _make_webm(with_duration=True, duration_val=1.0)
    out = _run_js(browser_page, src, mime="video/webm", elapsed=1500)
    assert len(out) == len(src)                     # 있으면 길이 그대로 값만 갱신
    # Duration 요소(float32)가 1500.0으로 갱신됐는지 직접 확인
    i = out.find(b"\x44\x89\x84")
    assert i > 0
    val = struct.unpack(">f", out[i + 3:i + 7])[0]
    assert val == pytest.approx(1500.0)


def _webm_state(data: bytes) -> dict:
    tops = _ebml_scan(data, 0, len(data))
    seg = next(e for e in tops if e["id"] == 0x18538067)
    lv1 = _ebml_scan(data, seg["ds"], seg["de"])
    info = next(e for e in lv1 if e["id"] == 0x1549A966)
    tracks = next(e for e in lv1 if e["id"] == 0x1654AE6B)
    cluster = next(e for e in lv1 if e["id"] == 0x1F43B675)
    cues = next(e for e in lv1 if e["id"] == 0x1C53BB6B)
    seek = next(e for e in lv1 if e["id"] == 0x114D9B74)
    kids = _ebml_scan(data, info["ds"], info["de"])
    dur_el = next((e for e in kids if e["id"] == 0x4489), None)
    dur_val = struct.unpack(">d" if dur_el["size"] == 8 else ">f", data[dur_el["ds"]:dur_el["de"]])[0] if dur_el else None
    seeks = {}
    for e in _ebml_scan(data, seek["ds"], seek["de"]):
        sk = _ebml_scan(data, e["ds"], e["de"])
        sid = next(k for k in sk if k["id"] == 0x53AB)
        pos = next(k for k in sk if k["id"] == 0x53AC)
        target = int.from_bytes(data[sid["ds"]:sid["de"]], "big")
        seeks[{0x1F43B675: "cluster", 0x1C53BB6B: "cues", 0x1549A966: "info"}.get(target, hex(target))] = \
            int.from_bytes(data[pos["ds"]:pos["de"]], "big")
    cue_pos = None
    for cp in _ebml_scan(data, cues["ds"], cues["de"]):
        if cp["id"] != 0xBB:
            continue
        for tp in _ebml_scan(data, cp["ds"], cp["de"]):
            if tp["id"] != 0xB7:
                continue
            for k in _ebml_scan(data, tp["ds"], tp["de"]):
                if k["id"] == 0xF1:
                    cue_pos = int.from_bytes(data[k["ds"]:k["de"]], "big")
    cluster_at = _ebml_scan(data, seg["ds"] + seeks.get("cluster", 0), seg["ds"] + seeks.get("cluster", 0) + 8)
    cues_at = _ebml_scan(data, seg["ds"] + seeks.get("cues", 0), seg["ds"] + seeks.get("cues", 0) + 8)
    return {
        "seg_ds": seg["ds"],
        "segment_size": seg["size"],
        "info": {"duration": dur_val},
        "info_size": info["size"],
        "info_pos": info["pos"] - seg["ds"],
        "seek": seeks,
        "cluster_pos": cluster["pos"] - seg["ds"],
        "cues_pos": cues["pos"] - seg["ds"],
        "cue_cluster_pos": cue_pos,
        "cluster_id_at_pos": cluster_at[0]["id"] if cluster_at else None,
        "cues_id_at_pos": cues_at[0]["id"] if cues_at else None,
    }
