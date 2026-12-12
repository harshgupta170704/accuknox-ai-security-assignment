# Assignment 3

## The project I'm proud of

**[github.com/harshgupta170704/MCP-Gateway-on-Kubernetes](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes)**

A multi-tenant gateway that sits between LLM agents (Claude Code, Cursor, or its own built-in chat agent) and the internal tool servers they call through the Model Context Protocol. A team gets one authenticated `/mcp` endpoint. Every tool call goes through per-role allow and deny rules and is written to an audit log. It deploys on Kubernetes with a single Helm chart.

## Why it's hard, in 3 lines

1. An LLM agent with tools is a confused deputy waiting to happen, so every tool call from every client, including my own chat agent (which signs a 3-minute HMAC token for the logged-in user), has to take the exact same path through auth, role checks, timeout and audit, and the user's token is never passed on to the upstream servers.
2. Tool outputs and tool descriptions come from systems I don't fully trust and can carry prompt injection, so I couldn't rely on the model behaving and had to limit what a hijacked session can do: least-privilege roles, a kill switch per upstream, an SSRF guard on registered URLs and NetworkPolicies so only the gateway can reach the tool servers.
3. Merging several MCP servers into one endpoint means tool names collide and one slow server can stall everyone, so tools are namespaced as `server__tool` and every upstream call has a timeout and each upstream has its own circuit breaker, while secrets stay useless if the database leaks (AES-256-GCM for upstream credentials, only SHA-256 hashes of API keys).

## If you want to look deeper

| What | Where |
|---|---|
| Written threat model (credential blast radius, token passthrough, indirect prompt injection, stolen keys, network isolation) | [`docs/threat-model.md`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/blob/main/docs/threat-model.md) |
| Design notes | [`docs/design.md`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/blob/main/docs/design.md) |
| Narrated demo video (7 min) | [`docs/project-demo-walkthrough.mp4`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/raw/main/docs/project-demo-walkthrough.mp4) |
| SSRF guard | [`apps/gateway/src/crypto.ts`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/blob/main/apps/gateway/src/crypto.ts) (`validateUpstreamUrl`) |
| Circuit breaker per upstream | [`apps/gateway/src/upstreams.ts`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/blob/main/apps/gateway/src/upstreams.ts) |
| NetworkPolicies | [`charts/mcp-platform/templates/60-networkpolicies.yaml`](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes/blob/main/charts/mcp-platform/templates/60-networkpolicies.yaml) |

The residual risk I'd still flag: no prompt-level defence fully stops indirect prompt injection when one session can both read untrusted data and call write tools. The gateway shrinks the blast radius with roles, per-tool deny rules and the kill switch. It doesn't make the model immune, and I wrote that down in the threat model instead of pretending otherwise. Adding a human confirmation step for destructive tools is the next thing on my list.
