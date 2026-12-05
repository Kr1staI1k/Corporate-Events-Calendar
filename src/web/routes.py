
from __future__ import annotations

from flask import Blueprint, jsonify, render_template

from .. import __version__

bp = Blueprint("main", __name__, template_folder="templates")


@bp.get("/")
def index():
    return render_template("index.html", version=__version__)


@bp.get("/health")
def health():
    return jsonify(status="ok", version=__version__)
