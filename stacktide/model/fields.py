import re

from .errors import InputError

IDENTIFIER = re.compile(r'[a-z][a-z0-9-]{0,31}', re.ASCII)


def object_fields(value, location, required, optional=()):
    if not isinstance(value, dict):
        raise InputError(location, '需要一个对象')
    unknown = value.keys() - set(required) - set(optional)
    missing = set(required) - value.keys()
    if unknown:
        raise InputError(location, f'无法识别的字段 {min(unknown)}')
    if missing:
        raise InputError(location, f'缺少字段 {min(missing)}')
    return value


def integer(value, location, low, high):
    if type(value) is not int or not low <= value <= high:
        raise InputError(location, f'需要 {low} 到 {high} 之间的整数')
    return value


def identifier(value, location):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise InputError(location, '需要以小写英文字母开头的标识，后面可加小写字母、数字或短横线')
    return value


def content_key(value, location):
    if not isinstance(value, str) or not value or len(value) > 64 or value != value.strip() \
            or not value.isprintable():
        raise InputError(location, '物料内容键需要 1 到 64 个可见字符，首尾不留空白')
    return value


def array(value, location, low, high):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise InputError(location, f'需要包含 {low} 到 {high} 项的数组')
    return value


def unique_ids(items, location):
    found = set()
    for key in items:
        if key in found:
            raise InputError(location, f'标识 {key} 重复')
        found.add(key)
