from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import pandas as pd
from shapely import wkt
from shapely.geometry import mapping

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "Nawabpet(mandal).csv"
HTML_PATH = BASE_DIR / "index.html"

app = Flask(__name__)
CORS(app)

REQUIRED_COLUMNS = ["WKT", "State", "District", "Mandal", "Village", "Survey_No"]


def clean(value):
    return str(value).strip()


def load_data():
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"CSV not found: {CSV_PATH}")

    frame = pd.read_csv(CSV_PATH, dtype=str, encoding="utf-8-sig", low_memory=False)
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError("Missing CSV columns: " + ", ".join(missing))

    frame = frame[REQUIRED_COLUMNS].fillna("")
    for column in ["State", "District", "Mandal", "Village", "Survey_No"]:
        frame[column] = frame[column].map(clean)

    frame = frame[frame["WKT"].str.strip().ne("")].copy()
    return frame


df = load_data()


def values_for(column, filters=None):
    selected = df
    filters = filters or {}
    for name, value in filters.items():
        if value:
            selected = selected[selected[name].str.casefold() == clean(value).casefold()]
    values = selected[column].drop_duplicates().tolist()
    return sorted(values, key=lambda item: item.casefold())


def feature_from_row(row):
    geometry = wkt.loads(row["WKT"])
    return {
        "type": "Feature",
        "properties": {
            "state": row["State"],
            "district": row["District"],
            "mandal": row["Mandal"],
            "village": row["Village"],
            "survey_no": row["Survey_No"],
        },
        "geometry": mapping(geometry),
    }


@app.get("/")
def home():
    return send_from_directory(BASE_DIR, HTML_PATH.name)


@app.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "records": int(len(df)),
        "states": int(df["State"].nunique()),
        "districts": int(df["District"].nunique()),
        "mandals": int(df["Mandal"].nunique()),
        "villages": int(df["Village"].nunique()),
    })


@app.get("/api/options")
def options():
    level = clean(request.args.get("level", "state")).lower()
    state = request.args.get("state", "")
    district = request.args.get("district", "")
    mandal = request.args.get("mandal", "")
    village = request.args.get("village", "")

    definitions = {
        "state": ("State", {}),
        "district": ("District", {"State": state}),
        "mandal": ("Mandal", {"State": state, "District": district}),
        "village": ("Village", {"State": state, "District": district, "Mandal": mandal}),
        "survey": ("Survey_No", {
            "State": state,
            "District": district,
            "Mandal": mandal,
            "Village": village,
        }),
    }

    if level not in definitions:
        return jsonify({"error": "Invalid level"}), 400

    column, filters = definitions[level]
    return jsonify({"level": level, "values": values_for(column, filters)})


@app.get("/api/parcels")
def parcels():
    state = clean(request.args.get("state", ""))
    district = clean(request.args.get("district", ""))
    mandal = clean(request.args.get("mandal", ""))
    village = clean(request.args.get("village", ""))
    survey = clean(request.args.get("survey", ""))

    selected = df
    filters = {
        "State": state,
        "District": district,
        "Mandal": mandal,
        "Village": village,
        "Survey_No": survey,
    }
    for column, value in filters.items():
        if value:
            selected = selected[selected[column].str.casefold() == value.casefold()]

    if selected.empty:
        return jsonify({
            "status": "nodata",
            "count": 0,
            "type": "FeatureCollection",
            "features": [],
        })

    features = []
    failed = []
    for index, row in selected.iterrows():
        try:
            features.append(feature_from_row(row))
        except Exception as exc:
            failed.append({"row": int(index) + 2, "message": str(exc)})

    return jsonify({
        "status": "available" if features else "error",
        "count": len(features),
        "failed": failed,
        "type": "FeatureCollection",
        "features": features,
    })


if __name__ == "__main__":
    print(f"Loaded {len(df):,} survey records from {CSV_PATH.name}")
    print("Open http://127.0.0.1:5000")
    app.run(host="0.0.0.0", port=5000, debug=True)
