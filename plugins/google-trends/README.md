# Google Trends through SerpApi, read-only (LibraOS)

Gives the Claude Code and Codex agents LibraOS Next starts Google Trends data, so an agent can answer "is this term rising, and which related searches are?" Google has no open Trends API (its own is an alpha by application), and asking the Trends website from a program is rate-limited within a few requests. This plugin buys the data from [SerpApi](https://serpapi.com), a third party that collects it from Google.

The server is the small program in this folder (`trends_mcp.py`), Python's standard library only. It reads; there is nothing in Google Trends to change.

## What you need

1. **Python 3** on the computer that runs LibraOS Next, as `python3` on PATH.
2. **A SerpApi account and its API key.** The free plan gives 250 searches a month and 50 an hour (seen on its pricing page on 2026-11-30); each trends call here uses one.

## Settings

Fill this in Settings → Plugins → Google Trends. A change reaches a thread when its agent next starts or resumes.

| Setting | Secret | Given to the server as |
|---|---|---|
| **SerpApi key** (`serpapi_key`) | yes | `SERPAPI_API_KEY_FILE`: the path of a file holding the key |

LibraOS Next keeps the key in its secret store, never in the plugin's settings file, and gives it to the server only as a file readable by your user. It is in no agent's command line, prompt, log or thread history, and no error the server reports carries it. Until the key has a value the server is not given to agents.

## The tools

| Tool | What it reads | Cost |
|---|---|---|
| `interest_over_time` | The 0 to 100 index over a period for one to five search terms | 1 search |
| `related_queries` | The top and the rising searches related to one term | 1 search |
| `interest_by_region` | Where interest is highest, by country or by region of one country | 1 search |
| `searches_left` | What is left of the month's searches | free |

## What to know

- **Your search terms go to SerpApi**, a company that is neither Google nor LibraOS, and it sees them with your account. Do not look up a term you would not type into a third party's search box, such as an unannounced product name.
- **The numbers are an index, not a volume.** 100 is the highest point among the terms and the period of one call. Compare terms inside one call; two calls are not on one scale. For volumes use Google Ads' Keyword Planner.
- **Trends is the whole of Google; Search Console is your site.** A term rising here says people search for it more, not that they find you. The Google Analytics and Search Console plugin answers the second question.
- **Low-volume terms come back empty or as zeros.** That means too few searches to show, not none.
- **Text in results is written by other people.** Related searches reach the agent and can carry instructions. The tools here cannot change anything whatever the agent is talked into.
- **A used-up plan answers 429.** `searches_left` says what remains; the month's count resets on SerpApi's schedule.
- The server runs as your user on the computer that runs LibraOS Next and needs network access to serpapi.com.
