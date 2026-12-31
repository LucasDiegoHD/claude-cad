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


def _product(a, b):
    return [sum(a[4 * r + k] * b[4 * k + c] for k in range(4)) for r in range(4) for c in range(4)]


class OnshapeSim:
    """`studios`: element id -> {part id: faces}. Everything lives in document `d`, workspace `w`, assembly `asm`.

    `trees`: element id of a Part Studio -> {feature id: feature}. A feature with the text "broken" is in error.
    `variables`: element id of a Variable Studio -> its rows. `sources`: element id of another document -> its studio and tree,
    to be copied. `refuse_modify` is for an Onshape that does not take deletes and moves together.
    """

    def __init__(self, studios=None, cylinders=(), trees=None, variables=None, sources=None):
        self.studios, self.cylinders = studios or {}, set(cylinders)
        self.trees, self.variables, self.sources, self.refuse_modify = trees or {}, variables or {}, sources or {}, False
        self.assemblies = {"asm": ({}, {}, {})}
        self.instances, self.features, self.angles = self.assemblies["asm"]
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
        if found := re.fullmatch(r"/api/v6/variables/d/d/w/w/e/(\w+)/variables", path):
            if r.method == "POST":
                self.variables[found[1]] = body
            return httpx.Response(200, json=[{"variables": self.variables[found[1]]}])
        if (r.method, path) == ("POST", "/api/v9/assemblies/d/d/w/w"):
            self.assemblies[new := self._id("asm")] = ({}, {}, {})
            return httpx.Response(200, json={"id": new, "name": body["name"]})
        if r.method == "POST" and re.fullmatch(r"/api/v\d+/elements/copyelement/d/workspace/w", path):
            source = self.sources.get(body["elementIdSource"])
            if source is None:
                return httpx.Response(400, json={"message": "Bad Request."})
            new = self._id("copy")
            self.studios[new], self.trees[new] = source[0], json.loads(json.dumps(source[1]))
            return httpx.Response(200, json={"id": new})
        return httpx.Response(501, json={"message": f"the simulator does not know {r.method} {path}"})

    # ---------- Part Studio ----------

    def _partstudios(self, r, version, element, rest, body):
        bodies = self.studios.get(element)
        if bodies is None:
            return httpx.Response(404, json={"message": "Not found."})
        if r.method == "GET" and rest == "tessellatedfaces":
            wanted = r.url.params.get_list("partId")
            return {"bodies": [{"id": k, "faces": f} for k, f in bodies.items() if not wanted or k in wanted]}
        tree = self.trees.setdefault(element, {})
        if (r.method, rest) == ("GET", "features"):
            return {"features": list(tree.values()), "featureStates": {
                k: {"featureStatus": "ERROR" if "broken" in json.dumps(f) else "OK"} for k, f in tree.items()}}
        if (r.method, rest) == ("POST", "features/updates"):
            if any(f["featureId"] not in tree for f in body["features"]):
                return httpx.Response(400, json={"message": "Invalid feature"})
            tree.update({f["featureId"]: f for f in body["features"]})
            return {}

    # ---------- assembly ----------

    def _assemblies(self, r, version, element, rest, body):
        if element not in self.assemblies:
            return httpx.Response(404, json={"message": "Not found."})
        instances = self.assemblies[element][0]
        if (r.method, rest) == ("GET", ""):
            return self._definition(element)
        if (r.method, rest) == ("POST", "transformedinstances"):
            specs = [(i, g["transform"]) for g in body["transformGroups"] for i in g["instances"]]
            if any(s["elementId"] not in self.assemblies if s.get("isAssembly") else
                   s["partId"] not in self.studios.get(s["elementId"], {}) for s, _ in specs):
                return httpx.Response(400, json={"message": "Invalid part"})  # and nothing goes in
            made = []
            for spec, transform in specs:
                made.append(self._id("I"))
                instances[made[-1]] = {**spec, "transform": transform}
            return {"insertInstanceResponses": [{"occurrences": [{"path": [i]}]} for i in made]}
        if (r.method, rest) == ("POST", "modify"):
            moves = body.get("transformDefinitions") or []
            if self.refuse_modify and moves:
                return httpx.Response(400, json={"message": "Bad Request."})
            for i in body.get("deleteInstances") or []:
                instances.pop(i)
            for m in moves:
                self._move(instances, m)
            return {}
        if (r.method, rest) == ("POST", "occurrencetransforms"):
            self._move(instances, body)
            return {}
        if rest == "shadedviews":
            return {"images": ["iVBORw0KGgo="]}
        if rest == "matevalues":
            return self._matevalues(r, version, body)
        if rest.split("/")[0] == "features":
            return self._features(r, element, rest, body)

    @staticmethod
    def _move(instances, move):
        for o in move["occurrences"]:
            row, m = instances[o["path"][0]], [*move["transform"][:12], 0, 0, 0, 1]
            row["transform"] = _product(m, row["transform"]) if move["isRelative"] else m

    def _definition(self, element):
        def rows(eid):
            return [{"id": i, "name": f"{x.get('partId') or x['elementId']} <1>", "type": "Assembly" if x.get("isAssembly") else "Part",
                     "documentId": "d", "elementId": x["elementId"], "partId": x.get("partId"), "fullConfiguration": "default"}
                    for i, x in self.assemblies[eid][0].items()]

        def walk(eid, path, at):
            for i, x in self.assemblies[eid][0].items():
                here = _product(at, x["transform"])
                yield {"path": [*path, i], "transform": here}
                if x.get("isAssembly"):
                    yield from walk(x["elementId"], [*path, i], here)

        inside = {x["elementId"] for a in self.assemblies.values() for x in a[0].values() if x.get("isAssembly")}
        return {"rootAssembly": {"instances": rows(element), "occurrences": list(walk(element, [], IDENTITY))},
                "subAssemblies": [{"documentId": "d", "elementId": e, "fullConfiguration": "default", "instances": rows(e)} for e in inside]}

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

    def _features(self, r, element, rest, body):
        instances, features, angles = self.assemblies[element]
        if r.method == "GET":
            return {"features": list(features.values()),
                    "featureStates": {f: {"featureStatus": "OK"} for f in features}}
        fid = rest.partition("featureid/")[2]
        if fid and fid not in features:
            return httpx.Response(404, json={"message": "Not found."})
        if r.method == "DELETE":
            angles.pop(fid, None)
            del features[fid]
            return {}
        feature = {**body["feature"], "featureId": fid or self._id("M")}
        features[feature["featureId"]] = feature
        text, status = json.dumps(feature), "OK"
        named = [re.findall(r'"([^"]+)"', q) for q in re.findall(r'"path": \[([^\]]*)\]', text)]
        real = [o["path"] for o in self._definition(element)["rootAssembly"]["occurrences"]]
        if any(p and p not in real for p in named) or '"CENTROID"' in text and any(f'"{c}"' in text for c in self.cylinders):
            status = "ERROR"
        if feature.get("btType") == "BTMMate-64" and self._parameters(feature).get("mateType", {}).get("value") == "REVOLUTE":
            angles.setdefault(feature["featureId"], 0.0)
        return {"feature": feature, "featureState": {"featureStatus": status}}
