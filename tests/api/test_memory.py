"""Answers kept on this computer: when they serve, and when they must not."""

import asyncio

import httpx
import pytest

from onshape_mcp import server
from onshape_mcp.api import memory
from onshape_mcp.api.assemblies import AssemblyManager
from onshape_mcp.api.memory import NotRemembered, remembering
from tests.onshape_sim import OnshapeSim, box

ASM = {"documentId": "d", "workspaceId": "w", "elementId": "asm"}
TESS = "/api/v9/partstudios/d/d/w/w/e/ps/tessellatedfaces"


@pytest.fixture
def sim(monkeypatch):
    monkeypatch.setenv("ONSHAPE_API_LIMITE", "100")
    s = OnshapeSim({"ps": {"A": box((0, 0, 0), (10, 10, 10))}})
    monkeypatch.setattr(server, "client", c := s.client())
    monkeypatch.setattr(server, "assembly_manager", AssemblyManager(c))
    return s


async def check(sim, **extra):
    before = len(sim.requests)
    out = await server.dispatch("check_assembly_interference", {**ASM, **extra})
    return len(sim.requests) - before, out


@pytest.mark.asyncio
async def test_the_second_look_is_free_and_says_its_date(sim):
    part = {"partStudioElementId": "ps", "partId": "A"}
    await server.dispatch("add_assembly_instances", {**ASM, "instances": [part, {**part, "translateX": 5}]})
    assert (await check(sim))[0] == 1  # the insert already read the assembly
    calls, out = await check(sim)
    assert calls == 0 and '"clear": false' in out[0].text and "Lido da memória" in out[-1].text
    calls, out = await check(sim, fresh=True)
    assert calls == 2 and "nesta ação" in out[-1].text and "memória" not in out[-1].text

    await server.dispatch("delete_instance", {**ASM, "instanceIds": ["I2"]})
    calls, out = await check(sim)
    assert calls == 1 and '"clear": true' in out[0].text  # the assembly again, and the shapes from the memory


@pytest.mark.asyncio
async def test_a_change_in_a_part_studio_forgets_the_document(sim):
    c = server.client
    with remembering():
        await c.get(TESS)
        with pytest.raises(httpx.HTTPStatusError):
            await c.post("/api/v9/partstudios/d/d/w/w/e/other/features", data={})  # refused, and still not trusted
        await c.get(TESS)
    assert len(sim.requests) == 3


@pytest.mark.asyncio
async def test_a_tool_that_changes_things_reads_the_real_one(sim):
    c = server.client
    await c.get(TESS)
    await c.get(TESS)
    assert len(sim.requests) == 2
    with remembering("only"):
        await c.get(TESS)
        with pytest.raises(NotRemembered):
            await c.get(TESS, {"partId": "A"})
    assert len(sim.requests) == 2


@pytest.mark.asyncio
async def test_a_version_never_changes_and_also_answers_with_the_api_off(monkeypatch):
    sent = []

    def answer(r):
        sent.append(r)
        return httpx.Response(200, json={"n": len(sent)})

    c = OnshapeSim().client()
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    path = "/api/v9/partstudios/d/lib/v/ver/e/ps/tessellatedfaces"
    assert await c.get(path) == {"n": 1}
    await c.post("/api/v9/partstudios/d/lib/w/w/e/ps/features", data={})
    monkeypatch.setenv("ONSHAPE_API", "desligada")
    assert await c.get(path) == {"n": 1}
    with pytest.raises(RuntimeError, match="desligada"):
        await c.get("/api/v9/documents/d/lib/versions")


@pytest.mark.asyncio
async def test_an_answer_that_crosses_a_change_is_not_kept(monkeypatch):
    late = asyncio.Event()

    async def answer(r):
        if r.method == "GET":
            await late.wait()
        return httpx.Response(200, json={"old": True})

    c = OnshapeSim().client()
    c._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    reading = asyncio.create_task(c.get(TESS))
    await asyncio.sleep(0)
    await c.post("/api/v9/partstudios/d/d/w/w/e/ps/features", data={})
    late.set()
    await reading
    assert not list(memory.MEMORY_DIR.rglob("*.gz"))


@pytest.mark.asyncio
async def test_a_broken_file_is_read_again(sim):
    c = server.client
    await c.get(TESS)
    next(memory.MEMORY_DIR.rglob("*.gz")).write_bytes(b"broken")
    with remembering():
        assert (await c.get(TESS))["bodies"]
    assert len(sim.requests) == 2


@pytest.mark.asyncio
async def test_reading_tools_offer_fresh():
    tools = {t.name: t.inputSchema["properties"] for t in await server.advertised_tools()}
    assert "fresh" in tools["get_assembly"] and "fresh" not in tools["edit_sketch"]
