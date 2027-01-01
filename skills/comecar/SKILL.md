---
name: comecar
description: First use of the CAD plugin (getting started, primeiro uso). Checks the installation and the configuration without spending Onshape calls, explains what is missing in simple words and shows a sample plate. Use when the person has just installed it, asks how to configure it, says that the plugin does not work or asks what it does.
---

# First use

Portuguese version, for people: `SKILL.pt-BR.md`. The person may not know how to
program. Write in the language of the person, in simple words, one step at a time,
and say where to click. Nothing here spends an Onshape call.

1. **Server.** Call `get_api_usage`. If the tool does not exist or fails:
   - run `uv --version`. Without an answer, uv is missing: give the command from
     `INSTALL.md` (`INSTALL.pt-BR.md` in Portuguese) and ask the person to close and open Claude Code;
   - with uv installed, ask for `/mcp` and reconnect. The first time it downloads
     the components and can pass the waiting time.
2. **API.** The same answer says if the API is on.
   - Off: plans and drawings work; creating in Onshape does not. Explain how to
     turn it on in `/plugin`, tab **Installed**, but do not turn it on for the person.
   - On: say how many calls this computer has counted this year and the limit of
     the plan of the account. Do not check the key with a call without permission.
3. **Sample.** Call `generate_plate` without a document, with
   `{"name": "Sample plate", "thickness": "0.25 in", "holes": [{"id": "A",
   "diameter": "0.196 in", "at": [["0 in", "0 in"], ["5 in", "0 in"], ["0 in",
   "3 in"], ["5 in", "3 in"]]}, {"id": "B", "diameter": "1.125 in", "at":
   [["2.5 in", "1.5 in"]]}], "ribs": [["A1", "B1", "A4"], ["A2", "B1", "A3"]]}`.
   Show the mass and the warnings. If the person cannot see the drawing, describe it.
4. **Next step.** Say what is ready, what is missing and a request to try, such as
   "make the plan of a plate with 4 holes of 0.196 inch".

Never ask for the keys in the chat. They go only in the configuration screen of the
plugin. If the person pastes a key in the conversation, ask them to delete that pair
in the Onshape portal and create another.
