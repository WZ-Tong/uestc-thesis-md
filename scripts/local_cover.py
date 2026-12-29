"""Load a partial project-local cover without changing any public build inputs."""
from hashlib import sha256
import re

from private_export import (MARK, PROFILE, Refusal, cover_keys, decode, explicit,
                            ordinary, read, require, samples)
from word_config import LIMIT


_TITLES = ('title_zh', 'title_en')
_INVALID = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]')


def _text(value, label):
    # Labels are constants or names from the public cover schema only.
    require(isinstance(value, str) and not _INVALID.search(value),
            f'{label} 请填写单行字符串。')
    return value.strip()


def _parse(raw, cfg, example):
    try:
        data = decode(raw)
    except (ValueError, RecursionError):
        # JSON errors, especially duplicate keys, can contain private input.
        raise Refusal('本机封面资料须为无重复键的 UTF-8 JSON。') from None
    require(isinstance(data, dict) and data.keys() <= {*_TITLES, 'cover'},
            '本机封面资料只接受 title_zh、title_en 和 cover。')
    fields = cover_keys(cfg)
    values = data.get('cover', {})
    require(isinstance(values, dict) and values.keys() <= fields,
            'cover 须为对象，字段应与公开封面配置一致。')

    # An empty title requests the corresponding public title from the caller.
    titles = tuple(_text(data.get(k, ''), k) for k in _TITLES)
    cover = {}
    for key in fields:
        value = _text(values.get(key, ''), 'cover.' + key)
        cover[key] = value or example['cover'].get(key, MARK + '自定义字段示范值')
    return dict(titles=titles, cover=cover,
                stub_count=sum(MARK in val for val in (*titles, *cover.values())),
                fingerprint=sha256(raw).hexdigest())


def load(root, cfg):
    """Read only the fixed project file. Missing is distinct from invalid."""
    path = explicit(str(root)) / PROFILE
    try:
        info = ordinary(path, missing=True)
        if info is None:
            return None
        require(info.st_size <= LIMIT, '本机封面资料过大。')
        raw = read(path, private=True)
    except OSError:
        raise Refusal('无法读取本机封面资料。') from None
    return _parse(raw, cfg, samples(cfg))
