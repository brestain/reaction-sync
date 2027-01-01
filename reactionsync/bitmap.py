"""Retiming for Blu-ray PGS display sets and standard DVD/VobSub packets."""

from fractions import Fraction
from struct import pack

from .subtitles import spans


def _segments(data):
    pos = 0
    while pos < len(data):
        n = int.from_bytes(data[pos + 1 : pos + 3], "big")
        stop = pos + n + 3
        if stop > len(data):
            raise ValueError("PGS 字幕段不完整")
        yield data[pos], data[pos + 3 : stop]
        pos = stop


def _segment(kind, data):
    return pack(">BH", kind, len(data)) + data


def _displays(container, stream, origin):
    """Resolve retained PGS objects and palettes before any seeks or repeats."""
    objects, palettes = {}, {}
    windows = b""
    pcs = None
    for packet in container.demux(stream):
        for kind, data in _segments(bytes(packet)):
            if kind == 0x16:
                if len(data) < 11 or packet.pts is None:
                    raise ValueError("PGS 合成信息不完整")
                start = float(packet.pts * packet.time_base) - origin
                pcs = data
                if pcs[7] & 0x80:
                    objects.clear()
                    palettes.clear()
                    windows = b""
            elif kind == 0x17:
                windows = _segment(kind, data)
            elif kind == 0x14:
                palette = palettes.setdefault(data[0], {})
                for j in range(2, len(data), 5):
                    palette[data[j]] = data[j : j + 5]
            elif kind == 0x15:
                if data[3] & 0x80:
                    objects[data[:2]] = []
                objects[data[:2]].append(_segment(kind, data))
            elif kind == 0x80 and pcs is not None:
                if not pcs[10]:
                    yield start, None
                else:
                    # Every displayed image starts a fresh epoch. A replay can
                    # now start in the middle of a sequence of palette updates.
                    active = pcs[:7] + b"\x80\x00" + pcs[9:]
                    palette = bytes((pcs[9], 0)) + b"".join(palettes[pcs[9]].values())
                    refs = {}
                    pos = 11
                    for _ in range(pcs[10]):
                        ref = pcs[pos : pos + 2]
                        refs[ref] = b"".join(objects[ref])
                        pos += 16 if pcs[pos + 3] & 0x80 else 8
                    image = (
                        _segment(0x16, active)
                        + windows
                        + _segment(0x14, palette)
                        + b"".join(refs.values())
                        + _segment(0x80, b"")
                    )
                    yield start, image
                pcs = None


def _pgs(container, stream, origin, clips):
    prev = None
    end = max(c.at(c.end) for c in clips)
    for t, image in _displays(container, stream, origin):
        if prev and t > prev[0]:
            for s, e in spans(prev[0], t, clips):
                yield s, e, prev[1]
        prev = (t, image) if image else None
    if prev and end > prev[0]:
        for s, e in spans(prev[0], end, clips):
            yield s, e, prev[1]


def _dvd_times(data, seconds):
    # Each DVD subpicture carries its own display control sequence. Its stop
    # command must agree with the new Matroska duration, even across pauses.
    buf = bytearray(data)
    pos = int.from_bytes(buf[2:4], "big")
    if pos < 4 or pos + 4 > len(buf):
        raise ValueError("无法识别 DVD 字幕控制序列")
    buf[pos : pos + 2] = b"\0\0"
    nxt = int.from_bytes(buf[pos + 2 : pos + 4], "big")
    if nxt != pos:
        if (
            nxt <= pos
            or nxt + 5 > len(buf)
            or int.from_bytes(buf[nxt + 2 : nxt + 4], "big") != nxt
            or buf[nxt + 4] != 2
        ):
            raise ValueError("暂不支持包含多段动态控制的 DVD 字幕")
        ticks = max(1, round(seconds * 90000 / 1024))
        buf[nxt : nxt + 2] = ticks.to_bytes(2, "big")
    return bytes(buf)


def _dvd(container, stream, origin, clips):
    for packet in container.demux(stream):
        if not packet.size or packet.pts is None:
            continue
        obj = stream.codec_context.decode2(packet)
        if obj is None or not len(obj):
            continue
        base = float(packet.pts * packet.time_base) - origin
        start = base + obj.start_display_time / 1000
        end = base + obj.end_display_time / 1000
        if obj.end_display_time in (0, 0xFFFFFFFF) and packet.duration:
            end = base + float(packet.duration * packet.time_base)
        if end <= start or end - start > 746:
            raise ValueError("DVD 字幕没有可用的结束时间")
        for s, e in spans(start, end, clips):
            while e - s > 740:
                yield s, s + 740, _dvd_times(packet, 740)
                s += 740
            yield s, e, _dvd_times(packet, e - s)


def convert(path, index, origin, clips, dest):
    """Write a subtitle-only Matroska file, without OCR or video burn-in."""
    import av

    with av.open(str(path)) as src:
        stream = src.streams.subtitles[index]
        pgs = stream.name in ("pgssub", "hdmv_pgs_subtitle")
        decoder = _pgs if pgs else _dvd
        cues = sorted(decoder(src, stream, origin, clips), key=lambda c: c[0])
        if not cues:
            return False
        with av.open(str(dest), "w", format="matroska") as out:
            target = out.add_stream_from_template(stream, opaque=True)
            tick = Fraction(1, 1000)

            def emit(data, t, duration):
                packet = av.Packet(data)
                packet.stream = target
                packet.time_base = tick
                packet.pts = packet.dts = t
                packet.duration = duration
                packet.is_keyframe = True
                out.mux(packet)

            for i, (s, e, data) in enumerate(cues):
                start, end = round(s * 1000), round(e * 1000)
                if end <= start:
                    continue
                emit(data, start, end - start)
                if pgs and (i + 1 == len(cues) or round(cues[i + 1][0] * 1000) > end):
                    clear = data[3:10] + b"\0\0\0\0"
                    emit(_segment(0x16, clear) + _segment(0x80, b""), end, 0)
        return True
