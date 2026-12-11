"""Shared internship tracks and conservative title matching for direct boards."""

from enum import StrEnum


class InternshipTrack(StrEnum):
    all = "all"
    software = "software"
    data = "data"
    product = "product"
    hardware = "hardware"
    security = "security"
    quant = "quant"


TITLE_PATTERNS = {
    InternshipTrack.software: (
        r"\m(software|swe|frontend|front-end|backend|back-end|full.stack|developer|devops)\M"
    ),
    InternshipTrack.data: (
        r"\m(data|machine learning|artificial intelligence|ml|ai|applied scientist)\M"
    ),
    InternshipTrack.product: r"\m(product|ux|ui|user experience)\M",
    InternshipTrack.hardware: (
        r"\m(hardware|electrical|mechanical|firmware|fpga|asic|robotics|embedded)\M"
    ),
    InternshipTrack.security: r"\m(cyber|cybersecurity|security|appsec|infosec)\M",
    InternshipTrack.quant: r"\m(quant|quantitative|trading)\M",
}

TRACKER_CATEGORIES = {
    "software": InternshipTrack.software,
    "software engineering": InternshipTrack.software,
    "ai/ml/data": InternshipTrack.data,
    "data science, ai & machine learning": InternshipTrack.data,
    "data / ml / ai": InternshipTrack.data,
    "product": InternshipTrack.product,
    "product management": InternshipTrack.product,
    "hardware": InternshipTrack.hardware,
    "quant": InternshipTrack.quant,
}


def tracker_category(value: object) -> InternshipTrack | None:
    return TRACKER_CATEGORIES.get(value.strip().lower()) if isinstance(value, str) else None
