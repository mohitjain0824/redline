# Daily playbook: exactly what to do

## Decisions made for you

Every choice below is final for v1. Don't spend time reconsidering any of them.

| Decision | Choice | Why |
| --- | --- | --- |
| Azure region | **East US 2** for everything | Widest model availability for Global Standard deployments; latency from Bengaluru doesn't matter for this app. Backup: Sweden Central |
| Main AI model | **mistral-large-3 now; gpt-5.4 when quota is approve**d | Strong, widely available in Foundry, used for compliance checks and redlines |
| Cheap AI model | **mistral-small-2503 now; gpt-5.4-mini when quota is approve**d | Clause classification, routing, Q\&A; keeps cost per contract low |
| Embedding model | **cohere-embed-v5-pro now; text-embedding-3-large when quota is approved** | Works with AI Search hybrid retrieval. Switching later means re-indexing the playbook with one command |
| Claude model in Claude Code | **Sonnet** for everything | Best speed per unit of Pro usage. Switch to Opus only if Sonnet fails the same bug twice |
| Claude Code permission mode | **Plan** to start a milestone, then **Accept edits** | You approve the plan once; Claude still asks before running commands |
| Resource group | `rg-redline-dev` | One place to see, cost-track and delete everything |
| GitHub repo | `redline`, public | Recruiters can see it; GitHub Actions is free for public repos |
| Budget alert | ₹2,000 | Email at 50%, 80%, 100% |
| Work hours | 08:00 to 20:00 | Gives you 3 Pro usage windows a day (see next section) |

## How every day runs

Your Pro limit refills 5 hours after your first message of a window. Starting at 08:00 sharp gives you three windows a day: 08:00, 13:00 and 18:00. Every build day follows the same routine; only the milestone number changes.

| Time | What you do |
| --- | --- |
| 08:00 | Window 1 starts. Open the Claude app, **Code** tab, **New session**, environment **Local**, folder `redline`, model **Sonnet**, mode **Plan** |
| 08:05 | Paste **prompt 2** from the "Fast build with Claude Code" tab, with the day's milestone number (for example `M03`). Press Enter |
| 08:15 | Read Claude's plan. If it touches files outside the milestone, or skips an acceptance test, type what to fix. When it looks right, click to approve and switch mode to **Accept edits** |
| 08:20 to 13:00 | Claude builds. Approve command prompts that run `make`, `uv`, `npm`, `docker`, `git`. Say **No** to anything that deletes Azure resources unless the milestone asks for it. Meanwhile, do the day's "only you" tasks |
| When the limit runs out | Don't wait idle. Do the day's checks in the terminal pane (`Ctrl+backtick`): run the commands listed for the day and write down the numbers |
| 13:00 | Window 2. In the **same** session, type: `Continue the milestone. Here is what I found when checking: [paste errors or numbers]` |
| 18:00 | Window 3 (if needed). Finish, then type `/code-review`, then paste **prompt 4** |
| End of day | Paste **prompt 5**. Then on GitHub: open the pull request, click **Merge**. Tick the day's checkbox below |

**Three rules**

1. A day is done only when every "Done when" check passes. If it doesn't, the next day starts by finishing it.
2. Never type real contracts or personal data into anything. All data is synthetic.
3. If Claude goes in circles on the same error 3 times, stop it (stop button) and use "When something goes wrong" at the bottom.

## Day 0 (today, Fri 11 Dec): setup, about 4 hours

Today you create the accounts and install the tools; Claude Code writes the project plan files. Do the steps in order and tick each one.

### A. Azure account (45 min)

- [x] Go to `azure.microsoft.com/free`, click **Start free**, sign in with your personal Microsoft account, verify your phone, add your card, accept.
- [x] **Upgrade to pay-as-you-go right away.** In the Azure portal (`portal.azure.com`), search **Subscriptions**, open yours, click **Upgrade**. New free-trial subscriptions often get 0 quota for OpenAI models; upgrading is what unlocks quota. The free services still apply; you pay only beyond them.
- [x] Search **Cost Management** → **Budgets** → **Add**. Scope: your subscription. Amount: ₹2,000 monthly. Alerts: 50%, 80%, 100% to your email. Save.
- [x] Search **Resource groups** → **Create**. Name `rg-redline-dev`, region **East US 2** → **Review + create** → **Create**.

### B. AI models in Microsoft Foundry (30 min, plus waiting)

- [x] Go to `ai.azure.com`, click **Create project**. Name `m``j``-``re``dline`, resource group `rg-redline-dev`, region **East US 2**.
- [x] In the project, open **Models + endpoints** → **Deploy model**. Deploy `gpt-5.4` with deployment type **Global Standard** and deployment name `gpt-5.4`. Repeat for `gpt-5.4-mini` and `text-embedding-3-large`. (no quota, or pay-as-you-go options for gpts, so instead deployed - mistral-large-3, mistral-small-2503, cohere-embed-v5-pro)
- [x] **If you see "insufficient quota" or 0 TPM:** open the **Quota** page in Foundry and request East US 2 quota: 50K TPM for gpt-5.4, 100K for gpt-5.4-mini, 50K for text-embedding-3-large. Approval can take a day or more.
- [x] **While quota is pending:** deploy any non-OpenAI chat model the catalog lets you deploy (Mistral, Llama or DeepSeek). They use a separate allocation, so you can start Day 1 with it and switch later by changing one line in `.env`.
- [x] From the project overview, copy the **endpoint** and **key** into a note. Never paste them in chat.

### C. Install the tools (60 min)

**Windows** (PowerShell, normal user):

```text
wsl --install
winget install Git.Git
winget install Docker.DockerDesktop
winget install OpenJS.NodeJS.LTS
winget install Python.Python.3.12
winget install astral-sh.uv
winget install Microsoft.AzureCLI
winget install GitHub.cli
```

Restart the laptop after `wsl --install`, then open Docker Desktop once and let it finish starting.

**Mac** (Terminal): install Homebrew from `brew.sh`, then:

```text
brew install git node python@3.12 uv azure-cli gh
brew install --cask docker
```

Then on either system:

- [x] Close and reopen the terminal. Run `git --version`, `docker --version`, `node --version`, `uv --version`, `az --version`, `gh --version`. Each should print a version.
- [x] Run `az login` (browser opens, sign in to Azure) and `gh auth login` (choose GitHub.com, HTTPS, log in with browser).
- [x] Download the Claude desktop app from `claude.ai/download`, install, sign in with your Pro account.

### D. Create the repo (15 min)

In the terminal, go to your Documents folder and run:

```text
gh repo create redline --public --clone
cd redline
echo "# Redline" > README.md
git add .
git commit -m "init"
git push -u origin main
```

- [x] In this doc, export three tabs as Markdown into `redline/docs/` (create the folder): Redline spec (Azure) as `source-plan-spec.md`, Fast build as `source-plan-build.md`, Daily playbook as `source-plan-playbook.md`.

### E. Let Claude Code write the plan files (60 min)

- [x] Claude app → **Code** tab → **New session** → environment **Local** → **Open folder…** → `redline`. Model **Sonnet**, mode **Plan**.
- [ ] Paste **prompt 1** from the "Fast build with Claude Code" tab. Read the plan, approve, switch to **Accept edits**.
- [ ] When it finishes, type: `Copy .env.example to .env and fill in the current deployment names.` Then open `.env` in the file pane and paste your endpoint and key yourself.
- [ ] Type: `Add Azure MCP Server, Microsoft Learn MCP and Playwright MCP to .mcp.json at the repo root. Then run make smoke.`
- [ ] Close the session and start a new one so the MCP servers load.

**Day 0 is done when:** the smoke test prints OK three times (or OK for the stand-in model while quota is pending), the plan files are pushed to GitHub, and you have skimmed `docs/milestones/M01.md` to `M10.md`.

## Day 1 to Day 11

Each day: follow the routine above with the milestone shown, do the "only you" tasks while Claude builds, then run the checks yourself in the terminal pane. Tick the day when every check passes.

### Day 1, Sat 12 Dec: M01 Foundation and fake contracts

- [ ] Paste prompt 2 with `M01`.
- [ ] **Only you:** open 2 generated contracts in `data/contracts/dev/` and their label file. For 20 clauses, check the label matches the text (a clause with no liability cap should be labelled high or critical). Tell Claude about any wrong ones.
- [ ] **Check:** run `make up`, then open `http://localhost:4200` (app shell loads) and `http://localhost:8000/docs` (API page loads). On GitHub, the **Actions** tab shows a green tick.

### Day 2, Sun 13 Dec: M02 Reading contracts and extracting clauses

- [ ] Paste prompt 2 with `M02`.
- [ ] **Only you:** if GPT quota was approved, deploy the three GPT models, then tell Claude: "Switch .env to gpt-5.4, gpt-5.4-mini and text-embedding-3-large, re-run make smoke, and re-index if needed." Otherwise keep the Mistral and Cohere names in `.env`.
- [ ] **Check:** run `make eval-extract`. Classification must be at least 85%. Upload one contract in the app's inbox page and see it listed.

### Day 3, Mon 14 Dec: M03 Search and compliance checks

- [ ] Paste prompt 2 with `M03`.
- [ ] **Only you:** in the Azure portal, open `rg-redline-dev` and confirm the AI Search service is on the **Free** tier.
- [ ] **Check:** run `make eval-retrieval` (hit@3 at least 85%). Run `make review FILE=data/contracts/dev/contract-01.pdf` and read the findings it prints.

### Day 4, Tue 15 Dec: M04 Redlines and the quality gate

- [ ] Paste prompt 2 with `M04`. After the build, paste **prompt 3** (quality loop).
- [ ] **Check:** run `make eval-test` once. Gate: high-risk recall at least 90%, precision at least 75%, correct rule cited at least 85%.
- [ ] **If the gate fails:** don't start Day 5. Tomorrow morning, start a new session and type: `The quality gate failed with these numbers: [paste]. Do error analysis on the dev set and fix the top 3 causes.`

### Day 5, Wed 16 Dec: M05 part 1, the review workflow

- [ ] Paste prompt 2 with `M05` and add: `Do part 1 only: graph, interrupt, checkpointer, job queue, worker.`
- [ ] **Check:** run `make demo`. While a review runs, run `docker compose stop worker`, wait 10 seconds, run `docker compose start worker`. The review must finish without starting over.

### Day 6, Thu 17 Dec: M05 part 2, live updates and approvals

- [ ] Paste prompt 2 with `M05` and add: `Do part 2: SSE, approvals API, audit log, summary, DOCX export, live activity stream in the UI.`
- [ ] **Check:** start a review in the app and watch the live activity list fill. Turn Wi-Fi off for 10 seconds and back on: the list continues without gaps. Download the DOCX and open it in Word.

### Day 7, Fri 18 Dec: M06 The full app working end to end

- [ ] Paste prompt 2 with `M06`.
- [ ] **Check:** in the app, upload a contract, watch it review, accept one redline, edit one, reject one, approve a high-risk item, download the memo. Ask the chat panel "What is the termination notice period?" and check the answer has a citation.

### Day 8, Sat 19 Dec: M07 Login and roles

- [ ] Paste prompt 2 with `M07`.
- [ ] **Only you:** Claude will create the Entra ID app and give you a consent link or a portal step. Open it and click **Accept**. Create two test users when asked (Analyst and Manager).
- [ ] **Check:** log in as Analyst: you can review but not approve high-risk items. Log in as Manager: you can approve. Run `make e2e`: 3 tests pass.

### Day 9, Sun 20 Dec: M08 Safety, MCP and tracing

- [ ] Paste prompt 2 with `M08`.
- [ ] **Check:** run `make eval-attacks` (at least 14 of 15 neutralised). In the Azure portal, open Application Insights → **Transaction search** and find one review as a single trace.

### Day 10, Mon 21 Dec: M09 Put it on the internet

- [ ] Paste prompt 2 with `M09`.
- [ ] **Only you:** approve each Azure resource Claude asks to create. If GitHub asks you to approve the deploy workflow, approve it in the repo's **Actions** tab.
- [ ] **Check:** open the public URL Claude gives you on your phone. Log in with both demo accounts. Check the budget page in Azure shows under ₹2,000.

### Day 11, Tue 22 Dec: M10 Polish and ship v1.0

- [ ] Paste prompt 2 with `M10`.
- [ ] **Only you:** record a 4-minute screen video following `docs/demo-script.md` (Windows: Win+G Game Bar; Mac: Cmd+Shift+5). Upload it to YouTube as unlisted and add the link to the README.
- [ ] **Check:** run `make eval-test`. The README shows the final numbers against every Success metric. Claude tags `v1.0`.

### Day 12 to 13, Wed 23 to Thu 24 Dec: buffer

- [ ] Fix anything that slipped, in the order the days failed. If nothing slipped, you're done early.

## When something goes wrong

Most problems fall into five cases. Find yours and do exactly what it says.

| Problem | What to do |
| --- | --- |
| A command fails with a red error | Copy the full error. In the Claude Code session, type: `This failed: [paste error]. Find the cause and fix it, then rerun the command.` |
| Claude repeats the same fix 3 times | Click stop. Start a new session, switch the model to **Opus**, and type: `Read @docs/progress.md. This error keeps coming back: [paste]. Find the root cause before changing code.` Switch back to Sonnet after |
| Pro limit reached mid-task | Note the time it resets. Run the day's checks yourself in the terminal pane. When the window opens, type `Continue the milestone` in the same session |
| Azure says "quota" or "not available in this region" | Ask in a regular Claude chat in this project with a screenshot. Don't let Claude Code create resources in a different region |
| Azure costs climb | Budget email at 50% means stop and check. In the portal, open Cost Management → **Cost analysis**, group by resource, and ask in chat what to scale down |

**Ending the day early or skipping a day:** paste prompt 5 so `docs/progress.md` is current. Tomorrow's session starts from that file, so nothing gets lost.
