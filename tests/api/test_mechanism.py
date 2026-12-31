"""move_mates and check_motion against a fake assembly that ignores writes like Onshape."""

import copy

import pytest

from onshape_mcp.api.mechanism import assembly_report, create_relation, run_positions, values_for_reading

W = ("d", "w", "e")


def _mate(fid, name, kind="SLIDER", limits=None):
    params = [{"parameterId": "mateType", "value": kind}]
    if limits:
        params += [{"parameterId": "limitsEnabled", "value": True},
                   {"parameterId": "limitZMin", "expression": limits[0]}, {"parameterId": "limitZMax", "expression": limits[1]}]
    return {"btType": "BTMMate-64", "featureId": fid, "name": name, "parameters": params}


class FakeOnshape:
    def __init__(self, mates, stuck_at=None, limits_fail=False):
        self.features = {m["featureId"]: m for m in mates}
        self.z = {m["featureId"]: 0.0 for m in mates}
        self.stuck_at, self.limits_fail, self.sent, self.seen = stuck_at, limits_fail, [], []
        self.follow = {}  # leader -> (follower, ratio)
        self.needed = []

    def require(self, calls, what):
        self.needed.append(calls)

    def _limited(self, fid):
        return any(p["parameterId"] == "limitsEnabled" and p["value"] for p in self.features[fid]["parameters"])

    async def get(self, path, params=None):
        if path.endswith("/features"):
            return {"features": copy.deepcopy(list(self.features.values())), "featureStates": {}}
        if path.endswith("/matevalues"):
            return {"mateValues": [{"featureId": f, "mateName": self.features[f]["name"], "jsonType": "Slider", "translationZ": z}
                                   for f, z in self.z.items()]}
        self.seen.append(dict(self.z))
        return {"rootAssembly": {"instances": [], "occurrences": []}}

    async def post(self, path, data=None, params=None):
        self.sent.append(path)
        if path.endswith("/matevalues"):
            assert "/v10/" in path
            for r in data["mateValues"]:
                fid, z = r["featureId"], r["translationZ"]
                other, ratio = self.follow.get(fid, (None, 1))
                if self._limited(fid) or (other and self._limited(other)) or z == self.stuck_at:
                    continue
                self.z[fid] = z
                if other:
                    self.z[other] = z * ratio
            return {}
        feature = data["feature"]
        turning_on = any(p.get("parameterId") == "limitsEnabled" and p["value"] for p in feature["parameters"])
        self.features[feature.get("featureId", "new")] = feature
        status = "ERROR" if self.limits_fail and turning_on else "OK"
        return {"feature": feature, "featureState": {"featureStatus": status}}


@pytest.mark.asyncio
async def test_check_motion_visits_each_position_and_restores():
    c = FakeOnshape([_mate("m1", "Stage 1", limits=("0 m", "0.385 m"))])
    before = copy.deepcopy(c.features)
    out = await run_positions(c, W, [{"Stage 1": 0}, {"Stage 1": "385 mm"}], check=True)
    assert [s["m1"] for s in c.seen] == [0, pytest.approx(0.385)]
    assert out["clear"] and out["restored"]
    assert c.z == {"m1": 0.0} and c.features == before
    assert c.needed == [1 + 2 * 3 + 3] and c.held == 0  # limits off, two positions, back home


@pytest.mark.asyncio
async def test_move_mates_stays_and_puts_the_limits_back():
    c = FakeOnshape([_mate("m1", "Stage 1", limits=("0 m", "0.385 m"))])
    await run_positions(c, W, [{"Stage 1": "200 mm"}], check=False)
    assert c.z["m1"] == pytest.approx(0.2) and c._limited("m1")


@pytest.mark.asyncio
async def test_past_the_limit_is_refused_before_any_change():
    c = FakeOnshape([_mate("m1", "Stage 1", limits=("0 m", "0.385 m"))])
    with pytest.raises(ValueError, match="past the limit"):
        await run_positions(c, W, [{"Stage 1": "400 mm"}], check=True)
    assert c.sent == []


@pytest.mark.asyncio
async def test_a_position_onshape_ignores_is_an_error_not_a_pass():
    c = FakeOnshape([_mate("m1", "Stage 1")], stuck_at=0.1)
    out = await run_positions(c, W, [{"Stage 1": 100}, {"Stage 1": 50}], check=True)
    assert "did not move" in out["results"][0]["error"]
    assert out["results"][1]["clear"] and not out["clear"]
    with pytest.raises(RuntimeError, match="did not move"):
        await run_positions(c, W, [{"Stage 1": 100}], check=False)


@pytest.mark.asyncio
async def test_limits_that_do_not_come_back_are_reported():
    c = FakeOnshape([_mate("m1", "Stage 1", limits=("0 m", "1 m"))], limits_fail=True)
    out = await run_positions(c, W, [{"Stage 1": 10}], check=True)
    assert out["restored"] is False and "Stage 1" in out["not_restored"][0]


@pytest.mark.asyncio
async def test_only_images_skips_the_solids_and_saves_reads():
    c = FakeOnshape([_mate("m1", "Stage 1")])
    reads, get, seen = [], c.get, []

    async def counted(path, params=None):
        reads.append(path.rsplit("/", 1)[1])
        return await get(path, params)

    async def picture(row):
        seen.append(c.z["m1"])

    c.get = counted
    out = await run_positions(c, W, [{"Stage 1": 100}, {"Stage 1": 50}], check=True, overlaps=False, picture=picture)
    assert seen == [pytest.approx(0.1), pytest.approx(0.05)] and c.z["m1"] == 0
    assert reads == ["features"] + ["matevalues"] * 4 and "clear" not in out and out["restored"]


@pytest.mark.asyncio
async def test_unknown_or_fixed_mates_are_named():
    c = FakeOnshape([_mate("m1", "Base", kind="FASTENED")])
    with pytest.raises(ValueError, match="0 matches.*Base"):
        await run_positions(c, W, [{"Arm": 1}], check=True)
    with pytest.raises(ValueError, match="only SLIDER"):
        await run_positions(c, W, [{"Base": 1}], check=True)


@pytest.mark.asyncio
async def test_relation_by_mate_name():
    c = FakeOnshape([_mate("m1", "Stage 1"), _mate("m2", "Carriage")])
    assert (await create_relation(c, W, "LINEAR", ["Stage 1", "Carriage"], ratio=1)).ok
    queries = c.features["new"]["parameters"][1]["queries"]
    assert [(q["featureId"], q["queryData"]) for q in queries] == [("m1", "Tz"), ("m2", "Tz")]


def test_values_in_mm_and_degrees():
    rows = values_for_reading([{"featureId": "m", "mateName": "Arm", "translationZ": 0.01, "rotationZ": 3.141592653589793}])
    assert rows == [{"mate_id": "m", "name": "Arm", "translationZ_mm": 10.0, "rotationZ_deg": 180.0}]


@pytest.mark.asyncio
async def test_report_counts_parts():
    part = {"type": "Part", "documentId": "d", "elementId": "ps", "partId": "J"}

    class C:
        async def get(self, path, params=None):
            if path.endswith("/massproperties"):
                return {"mass": [2.78, 2.7, 2.8], "centroid": [0, -0.1, 0.2], "massMissingCount": 1}
            if path.endswith("/features"):
                return {"features": [{"featureId": "f", "name": "Slide"}], "featureStates": {"f": {"featureStatus": "ERROR"}}}
            return {"rootAssembly": {"instances": [{**part, "id": i, "name": f"Rail <{i}>"} for i in "12"],
                                     "occurrences": [{"path": [i]} for i in "12"]}}

    out = await assembly_report(C(), W)
    assert out["parts"] == [{"name": "Rail", "quantity": 2, "from_library": False}]
    assert (out["mass_kg"], out["parts_without_mass"], out["features_not_ok"]) == (2.78, 1, ["Slide (ERROR)"])


def _cascade(ratio):
    c = FakeOnshape([_mate("m1", "Stage 1", limits=("0 m", "0.385 m")), _mate("m/2", "Carriage", limits=("0 m", "0.385 m"))])
    c.features["r"] = {"featureId": "r", "featureType": "mateRelation", "parameters": [
        {"parameterId": "matesQuery", "queries": [{"featureId": "m1"}, {"featureId": "m/2"}]}]}
    c.follow = {"m1": ("m/2", ratio)}
    return c


@pytest.mark.asyncio
async def test_limits_of_a_coupled_mate_do_not_hold_the_chain():
    c = _cascade(1)
    out = await run_positions(c, W, [{"Stage 1": "385 mm"}], check=True)
    assert out["clear"] and c.seen[0]["m/2"] == pytest.approx(0.385)
    assert c.z == {"m1": 0.0, "m/2": 0.0} and c._limited("m1") and c._limited("m/2")
    assert any(p.endswith("/featureid/m%2F2") for p in c.sent)


@pytest.mark.asyncio
async def test_a_follower_past_its_limit_is_not_clear():
    out = await run_positions(_cascade(2), W, [{"Stage 1": "385 mm"}], check=True)
    assert not out["clear"] and "Carriage" in out["results"][0]["error"] and out["restored"]
