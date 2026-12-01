"""Read-only deliverables visibility probe.

Logs in as the given user, then GETs the deliverables listing for each of the
three candidate project UUIDs. Prints only structural facts (counts, ids,
states) - never the token or password. GET only; mints no ticket.

    python deployments/evidence-20261129/deliverables-probe.py <username> <password>
"""
import http.client
import json
import sys

BASE = "http://oju-video-forge-api-1:8000"
PROJECTS = {
    "A_testproject-1(ojutest)": "2f7db182-5237-40d9-b001-4009e97263e6",
    "B_counsel-desk(ojutest)": "028afed6-2fbf-450d-a85d-8efb2f0d710c",
    "C_counsel-desk(akoso)": "fa2300f6-2704-4d9b-9c6d-4e6f390261a3",
}


def req(method, path, body=None, token=None):
    conn = http.client.HTTPConnection("oju-video-forge-api-1", 8000, timeout=60)
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    try:
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        return r.status, json.loads(r.read() or b"{}")
    finally:
        conn.close()


def main():
    user, password = sys.argv[1], sys.argv[2]
    status, data = req("POST", "/v1/auth/session", {"username": user, "password": password})
    if status != 200:
        print(f"login failed: {status} {data}")
        return 2
    token = data["access_token"]
    print(f"=== listing as {user} ===")
    for label, pid in PROJECTS.items():
        status, data = req("GET", f"/v1/projects/{pid}/deliverables", token=token)
        if status != 200:
            print(f"{label}: HTTP {status} {data}")
            continue
        print(f"{label}: HTTP {status} role={data['role']} total={data['total']} "
              f"excluded={data.get('excluded_count')}")
        for row in data["deliverables"]:
            arts = ",".join(a["filename"] for a in row["artifacts"]) or "-"
            print(f"   job={row['job_id']} op={row['operation']} state={row['workflow_status']} "
                  f"delivery={row['delivery_state']} ready={row['delivery_ready']} "
                  f"product={row['product_name']!r} artifacts=[{arts}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
