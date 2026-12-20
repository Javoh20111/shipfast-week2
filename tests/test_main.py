"""Test for T10: the whole pipeline on a tiny dataset, with the mock API."""
import json
import threading

import pytest

from mock_api.server import make_server
from shipfast.main import main

HEADER = ("shipment_id,customer_phone,carrier_code,origin_city,dest_city,created_at,promised_date,"
          "weight_kg,cost,currency,status,updated_at\n")


@pytest.fixture
def api_url():
    server = make_server(port=0, flaky=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def run(tmp_path, api_url, shipments, events):
    data, out = tmp_path / "data", tmp_path / "new" / "out"
    (data / "events").mkdir(parents=True)
    (data / "carriers.json").write_text(json.dumps({"carriers": [{"code": "SWF", "name": "Swift"},
                                                                 {"code": "YLD", "name": "Yo'ldosh"}]}))
    (data / "cities.json").write_text(json.dumps({"Tashkent": ["toshkent"], "Bukhara": []}))
    (data / "shipments.csv").write_text(HEADER + shipments, encoding="utf-8")
    (data / "events" / "a.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    assert main(["--data", str(data), "--out", str(out), "--api-url", api_url, "--api-key", "dev-key"]) == 0
    files = {p.name: p.read_text(encoding="utf-8") for p in out.iterdir()}
    return files, json.loads(files.pop("summary.json"))


def test_output_files(tmp_path, api_url):
    files, summary = run(
        tmp_path, api_url,
        "SF-1,901234567,swf,toshkent,Bukhara,2026-11-03 10:00,05.11.2026,1.5,$12.5,usd,Delivered,2026-11-03 10:00:00\n"
        "SF-2,n/a,SWF,Tashkent,Bukhara,2026-11-03 10:00,,500g,3,USD,created,2026-11-03 10:00:00\n"
        "SF-3,,SWF,Tashkent,Bukhara,2026-11-03 10:00,,1,0,USD,created,2026-11-03 10:00:00\n"
        "SF-4,,SWF,Tashkent,Bukhara,2026-11-03 10:00,2026-11-03,1,2,USD,lost,2026-11-03 10:00:00\n",
        [{"event_id": "E1", "shipment_id": "SF-1", "type": "delivered", "ts": "2026-11-04T10:30:00+05:00"},
         {"event_id": "E2", "shipment_id": "SF-4", "type": "delivered", "ts": "2026-11-04T10:00:00+05:00"}])

    assert files == {
        "clean_shipments.csv": HEADER +
            "SF-1,+998901234567,SWF,Tashkent,Bukhara,2026-11-03 10:00:00,2026-11-05,1.500,12.50,USD,delivered,2026-11-03 10:00:00\n"
            "SF-2,,SWF,Tashkent,Bukhara,2026-11-03 10:00:00,,0.500,3.00,USD,created,2026-11-03 10:00:00\n"
            "SF-4,,SWF,Tashkent,Bukhara,2026-11-03 10:00:00,2026-11-03,1.000,2.00,USD,lost,2026-11-03 10:00:00\n",
        "rejects.csv": "row,shipment_id,reason\n3,SF-3,BAD_COST\n",
        "delivery_metrics.csv": "shipment_id,delivered_at,transit_hours,on_time\n"
            "SF-1,2026-11-04 10:30:00,24.50,true\nSF-2,,,\nSF-4,2026-11-04 10:00:00,24.00,false\n",
        "carrier_report.csv": "carrier_code,carrier_name,shipments,delivered,on_time_rate,avg_transit_hours,revenue_usd\n"
            "SWF,Swift,3,2,0.5000,24.25,17.50\nYLD,Yo'ldosh,0,0,,,0.00\n",
    }
    assert summary == {"rows_read": 4, "clean": 3, "rejected": 1, "rejects_by_reason": {"BAD_COST": 1},
                       "events": {"files": 1, "lines": 2, "bad_lines": 0, "duplicates": 0, "events": 2},
                       "customers": 2500}


def test_no_shipments(tmp_path, api_url):
    files, summary = run(tmp_path, api_url, "", [])
    assert files["clean_shipments.csv"] == HEADER
    assert summary["rejects_by_reason"] == {}
