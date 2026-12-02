# Licence — a note, not a decision

This repository has **no LICENSE file yet, deliberately**. Publishing it without one means "all rights
reserved" by default (Berne Convention, no registration needed), which is the one outcome to avoid:
the directories this repository exists to earn — mcp.so, Glama, Smithery, the official MCP Registry,
`punkpeye/awesome-mcp-servers` — either reject an unlicensed repo or list it with a licence warning
attached. A licence warning next to our name is worse than the 30 seconds this decision takes.

## What is actually being licensed

Only the code in `examples/` — roughly 400 lines of HTTP plumbing (`urllib` calls, JSON-RPC framing,
a rate-limit pacer). It contains no Kosmobids business logic, no tender data, and no model weights.
Nothing about the service, the database or the brand is licensed by whatever you choose here.

## The two sensible options

| Licence | Why choose it | What it costs |
|---|---|---|
| **MIT** | Shortest, most recognised, and what MCP example repos overwhelmingly use. A directory reader, a client author or an LLM summarising the repo needs no thought. | Anyone may copy the examples into a commercial product without attribution beyond the notice. For 400 lines of plumbing that is a fair trade. |
| **Apache-2.0** | Adds an explicit patent grant and a trademark clause, which is the cleaner statement for a company repo. `awesome-mcp-servers` and most enterprise reviewers read it as "safe". | ~11 kB of boilerplate nobody reads; some old tooling chokes on the NOTICE file requirement. |

Pick **MIT** if the goal is maximum reuse and a clean directory listing. Pick **Apache-2.0** if a
lawyer will look at this or if the operator wants the patent grant on record. Either is defensible;
what is not defensible is leaving it undecided and publishing.

## The decision the owner has to make

1. Name the copyright holder **exactly as on /terms/**: `Piotr Osiński, trading as Code Fibers`.
2. Set the year to **2026**.
3. Add `LICENSE` with the chosen text, verbatim from <https://opensource.org/license/mit> or
   <https://www.apache.org/licenses/LICENSE-2.0>.
4. Add a `## Licence` section to `README.md` (it is already there, worded for "not decided") and
   replace it with one line: `MIT © 2026 Piotr Osiński, trading as Code Fibers.`
5. Add the SPDX identifier where tooling reads it — a `## Licence` line is enough for GitHub, which
   then shows the licence in the repository sidebar and in the directory listings that scrape it.

One thing that is **not** a licence question and should not be bundled with it: the trademark. Keep
the sentence in `README.md` that the name and the chevron mark are not granted by the code licence.
