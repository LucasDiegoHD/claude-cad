"""A small Onshape that lives in memory, for testing tools without spending calls.

It answers HTTP like the real one, with the shapes and the traps the team already met:
a mate with limits ignores writes, version 9 of matevalues does too, CENTROID fails on a
cylinder, and an insert is all or nothing. It does not solve mates: parts stay where they
are put. A path it does not know answers 501, so a test never passes on an invented answer.
"""

import json
import re
from urllib.parse import unquote

import httpx

from onshape_mcp.api.client import OnshapeClient, OnshapeCredentials

IDENTITY = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]


def box(lo, hi):
    """Body in mm, as faces with facets in meters."""
    faces = []
    for k in range(3):
        i, j = (k + 1) % 3, (k + 2) % 3
        for end, sign in ((lo, -1), (hi, 1)):
            points = []
            for a, b in ((lo, lo), (hi, lo), (hi, hi), (lo, hi)):
                p = [0.0] * 3
                p[k], p[i], p[j] = end[k] / 1e3, a[i] / 1e3, b[j] / 1e3
                points.append(dict(zip("xyz", p)))
            normal = dict(zip("xyz", [float(sign * (n == k)) for n in range(3)]))
            faces.append({"facets": [{"vertices": points, "normal": normal}]})
    return faces


class OnshapeSim:
    """`studios`: element id -> {part id: faces}. Everything lives in document `d`, workspace `w`, assembly `asm`."""

    def __init__(self, studios=None, cylinders=()):
        self.studios, self.cylinders = studios or {}, set(cylinders)
        self.instances, self.features, self.angles = {}, {}, {}
        self.requests, self.fail_at, self._next = [], None, 0

    def client(self):
        c = OnshapeClient(OnshapeCredentials(access_key="sim-access-key", secret_key="sim-secret-key", base_url="https://sim"))
        c._client = httpx.AsyncClient(transport=httpx.MockTransport(self._answer))
        return c

    def paths(self):
        return [f"{m} {p.split('/e/')[-1]}" for m, p, _ in self.requests]

    def _id(self, kind):
        self._next += 1
        return f"{kind}{self._next}"

    def _answer(self, r):
        path, body = unquote(r.url.path), json.loads(r.content or b"{}")
        self.requests.append((r.method, path, body))
        if self.fail_at == len(self.requests):
            raise httpx.ReadTimeout("", request=r)
        found = re.fullmatch(r"/api/v(\d+)/(assemblies|partstudios)/d/d/w/w/e/(\w+)(?:/(.*))?", path)
        if found:
            version, kind, element, rest = int(found[1]), found[2], found[3], found[4] or ""
            method = getattr(self, f"_{kind}", None)
            out = method(r, version, element, rest, body)
            if out is not None:
                return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)
        return httpx.Response(501, json={"message": f"the simulator does not know {r.method} {path}"})

    # ---------- Part Studio ----------

    def _partstudios(self, r, version, element, rest, body):
        bodies = self.studios.get(element)
        if bodies is None:
            return httpx.Response(404, json={"message": "Not found."})
        if r.method == "GET" and rest == "tessellatedfaces":
            wanted = r.url.params.get_list("partId")
            return {"bodies": [{"id": k, "faces": f} for k, f in bodies.items() if not wanted or k in wanted]}

    # ---------- assembly ----------

    def _assemblies(self, r, version, element, rest, body):
        if element != "asm":
            return httpx.Response(404, json={"message": "Not found."})
        if (r.method, rest) == ("GET", ""):
            return {"rootAssembly": {
                "instances": [{"id": i, "name": f"{x['partId']} <1>", "type": "Part", "documentId": "d", "elementId": x["elementId"],
                               "partId": x["partId"], "fullConfiguration": "default"} for i, x in self.instances.items()],
                "occurrences": [{"path": [i], "transform": x["transform"]} for i, x in self.instances.items()]}, "subAssemblies": []}
        if (r.method, rest) == ("POST", "transformedinstances"):
            specs = [(i, g["transform"]) for g in body["transformGroups"] for i in g["instances"]]
            if any(s["partId"] not in self.studios.get(s["elementId"], {}) for s, _ in specs):
                return httpx.Response(400, json={"message": "Invalid part"})  # and nothing goes in
            made = []
            for spec, transform in specs:
                made.append(self._id("I"))
                self.instances[made[-1]] = {**spec, "transform": transform}
            return {"insertInstanceResponses": [{"occurrences": [{"path": [i]}]} for i in made]}
        if (r.method, rest) == ("POST", "modify"):
            for i in body["deleteInstances"]:
                self.instances.pop(i)
            return {}
        if rest == "shadedviews":
            return {"images": ["iVBORw0KGgo="]}
        if rest == "matevalues":
            return self._matevalues(r, version, body)
        if rest.split("/")[0] == "features":
            return self._features(r, rest, body)

    @staticmethod
    def _parameters(feature):
        return {p["parameterId"]: p for p in feature["parameters"]}

    def _matevalues(self, r, version, body):
        if r.method == "GET":
            return {"mateValues": [{"featureId": f, "mateName": self.features[f]["name"], "jsonType": "Revolute", "rotationZ": a}
                                   for f, a in self.angles.items()]}
        for row in body["mateValues"]:
            limits = self._parameters(self.features[row["featureId"]]).get("limitsEnabled", {}).get("value")
            if version >= 10 and not limits:
                self.angles[row["featureId"]] = row["rotationZ"]
        return {}

    def _features(self, r, rest, body):
        if r.method == "GET":
            return {"features": list(self.features.values()),
                    "featureStates": {f: {"featureStatus": "OK"} for f in self.features}}
        fid = rest.partition("featureid/")[2]
        if fid and fid not in self.features:
            return httpx.Response(404, json={"message": "Not found."})
        if r.method == "DELETE":
            self.angles.pop(fid, None)
            del self.features[fid]
            return {}
        feature = {**body["feature"], "featureId": fid or self._id("M")}
        self.features[feature["featureId"]] = feature
        text, status = json.dumps(feature), "OK"
        named = [i for q in re.findall(r'"path": \[([^\]]*)\]', text) for i in re.findall(r'"([^"]+)"', q)]
        if any(i not in self.instances for i in named) or '"CENTROID"' in text and any(f'"{c}"' in text for c in self.cylinders):
            status = "ERROR"
        if feature.get("btType") == "BTMMate-64" and self._parameters(feature).get("mateType", {}).get("value") == "REVOLUTE":
            self.angles.setdefault(feature["featureId"], 0.0)
        return {"feature": feature, "featureState": {"featureStatus": status}}
