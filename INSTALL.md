**English** | [Português](INSTALL.pt-BR.md)

# Install the CAD plugin (mentors, Windows)

Claude installs almost everything. You approve the commands and answer the questions. You do not need to know how to program.

**Before you start, have:**

- a Claude account with a paid plan, which includes Claude Code;
- an Onshape account.

## 1. Install Claude Code

Open **PowerShell**: Start menu, type `powershell`, Enter. Paste:

```powershell
winget install --id Anthropic.ClaudeCode -e
```

**Close PowerShell and open it again.** Type `claude`, press Enter and sign in to your account.

## 2. Ask Claude to install the plugin

Paste in Claude:

> Install the team's CAD plugin on this Windows computer. Run, in this order, and explain each step to me: `winget install --id Git.Git -e`, `winget install --id astral-sh.uv -e`, `claude plugin marketplace add https://github.com/LucasDiegoHD/claude-cad.git` and `claude plugin install jarvis-onshape-mcp@jarvis-onshape-mcp`. Skip what is already installed. If a new command is not recognized, ask me to close and open PowerShell. Do not ask me for keys in the chat.

Claude asks for permission for each command: read it and approve. Windows may also ask for confirmation.

To do it by hand, paste the same four commands in PowerShell, one at a time. After the first two, close and open PowerShell.

## 3. Check

Close PowerShell, open it again, type `claude` and then:

```
/jarvis-onshape-mcp:comecar
```

Claude checks the installation and shows a sample plate. **You can already use it:** plans, drawings, weight and warnings work without a key and cost nothing.

## 4. Let Claude create the parts in Onshape

This part is yours alone: Claude must not see the keys.

1. Open <https://dev-portal.onshape.com/> and sign in with your Onshape account.
2. In **API keys**, create a new key. Mark only the permissions to **read** and **write** documents. Do not mark the ones to delete or share.
3. The portal shows the **Access Key** and the **Secret Key**. The Secret Key appears only once.
4. In Claude Code, type `/plugin`, open the **Installed** tab, choose the plugin and open its configuration. Paste the two keys and turn on **Use the Onshape API**.
5. Type `/mcp`, choose `onshape` and reconnect.

**Take care:**

- Each person uses their own key. Never paste a key in the chat, in a messaging app or in a file.
- A student account has 2,500 calls per year. A plate spends 6; a small set, about 20.
- The plugin stops by itself at 20 calls. To allow 20 more, reconnect in `/mcp`.
- Claude only creates a part after you approve the plan.

## How to ask

> Make the plan of a 1/8" gusset with 6 holes of 0.196".

> I want two equal plates with a 1x1 tube in the middle and 1 inch spacers in the corners.

To create it in Onshape, open an empty Part Studio and send the link of the tab.

## Language

Messages, drawings and feature names follow the language of the computer: Portuguese, or English for all the others. To choose, open the configuration of the plugin, as in step 4, type `en` or `pt` in **Language** and reconnect in `/mcp`.

## Update

You do not need to reinstall. Turn on the automatic update **once** on each computer:

1. In Claude Code, type `/plugin` and open the **Marketplaces** tab.
2. Choose `jarvis-onshape-mcp`.
3. Turn on **auto-update**.

After that, Claude Code downloads what is new by itself, a few minutes after you open a conversation. It takes effect the next time you open Claude Code. To use it right away, type `/reload-plugins`.

To update by hand, click **Update marketplace** in the same menu and then type `/reload-plugins`.

## If something goes wrong

| What appears | What to do |
|---|---|
| `uv` or `claude` is not recognized | Close PowerShell and open it again. If it continues, repeat step 1 |
| Error when adding the marketplace | Git is missing: run `winget install --id Git.Git -e`, close and open PowerShell and try again |
| The server `onshape` appears as `failed` | Type `/mcp` and reconnect. The first time it downloads components and can take a while |
| "The Onshape API is off" | Do step 4 |
| `401` | The key is wrong or was deleted: paste it again in the configuration |
| `429 Too Many Requests` | Time limit. Wait the minutes that the message says. It does not spend the quota |
| `402` | The quota of the year is over. Plans and drawings keep working |

For any other error, type `/jarvis-onshape-mcp:comecar` or paste the message in the Claude chat, without the keys.
