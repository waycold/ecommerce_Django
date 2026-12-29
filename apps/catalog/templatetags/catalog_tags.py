"""Storefront template filters for human-readable labels and safe media URLs."""

import re

from django import template

register = template.Library()

_AND_WORD_RE = re.compile(r'\band\b', re.IGNORECASE)
_WHITESPACE_RE = re.compile(r'\s+')


@register.filter
def pretty_category(value):
    """Format underscore-delimited category slugs into clean UI labels.

    Example: 'Video_Games' -> 'Video Games', 'Arts_Crafts_and_Sewing' -> 'Arts Crafts & Sewing'.
    """
    if not value:
        return ''
    text = str(value).replace('_', ' ')
    text = _AND_WORD_RE.sub('&', text)
    text = _WHITESPACE_RE.sub(' ', text).strip()
    return text


@register.filter
def safe_img_url(img_field):
    """Return a media field URL safely without hardcoding /uploads/ paths."""
    if not img_field:
        return ''
    try:
        return img_field.url
    except ValueError:
        return ''
