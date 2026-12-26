---
name: mcp-builder
description: Guide for creating high-quality MCP (Model Context Protocol) servers that enable LLMs to interact with external services through well-designed tools. Use when building MCP servers to integrate external APIs or services, whether in Python (MCP SDK, MCPServer) or Node/TypeScript (MCP SDK).
license: Complete terms in LICENSE.txt
prompt_index: false
---

# MCP Server Development Guide

## Overview

Create MCP (Model Context Protocol) servers that enable LLMs to interact with external services through well-designed tools. The quality of an MCP server is measured by how well it enables LLMs to accomplish real-world tasks.

## In OpenBeast

- **Our own server is the worked example.** `agents/mcp_server.py` is `MCPServer` from the mcp 2.x Python SDK (the version is pinned in `agents/requirements.txt`) and delegates to `agents/tools.py`; `docs/TOOLS.md` describes every tool. SDK 1.x's `mcp.server.fastmcp.FastMCP` is gone in 2.x (importing it raises an error that names the rename); `reference/python_mcp_server.md` is ported to `MCPServer`. When in doubt, read the installed SDK: `python3 -c 'import mcp,os;print(os.path.dirname(mcp.__file__))'`.
- **Bind to loopback, never elicit secrets.** An MCP server has no authentication of its own: an HTTP one binds `OPENBEAST_BIND` (default `127.0.0.1`), never `0.0.0.0`, and rejects requests whose `Host` or `Origin` is not local (DNS rebinding). Remote access to the stack goes through Tailscale Serve, not an open port (`docs/REFERENCE.md`, `BIND_HOST`). A server reads its API keys from the environment; it never asks the user for one through elicitation, which the MCP specification forbids for sensitive data.
- **Tool count: this guide and our measurements disagree.** Below it says to prioritise comprehensive API coverage. Our arsenal research found large tool surfaces hostile to Qwen-class local models, which is why the stack ships about twenty tools (`docs/TOOLS.md` has the current list) and prefers a CLI behind `bash` to another MCP server. For a server a local model will drive, prefer a few workflow tools; for one a frontier model will drive, the guide's advice stands.
- **Tool names.** The guide prefixes every tool with its service (`github_create_issue`). Ours are unprefixed (`read_file`, `bash`) because they are the model's base tools. A new server for an external service should use the prefix.
- **The specification, offline first.** Ask `platform_docs(query="...", source="mcp")` (or `scripts/docs.sh search "..." --source mcp` from bash) before anything online: beast-docs mirrors the released MCP specification (revision 2026-07-28 when this was written) and works with `OFFLINE=true`. The mirror leaves out the moving draft on purpose; read `specification/draft` only online, and say that it is a draft. For the SDKs, the installed package source is the offline reference.
- **Fetching docs online.** Where the guide says WebFetch, use `fetch`; where it says web search, `web_search`. Neither works with `OFFLINE=true`.
- **Reference files.** `skill("mcp-builder")` returns this file only; its header names this skill's directory. Read the others by that absolute path: `read_file("<skill dir>/reference/<file>")`. A relative `skills/...` path resolves against your working directory, so it works only when that is the OpenBeast checkout — not from Open WebUI, an OpenCode client in another project, or a sub-agent with its own workdir.
- **Evaluation harness not imported.** Upstream's `scripts/evaluation.py` sends the questions to Anthropic's hosted API. Write the question file as described in Phase 4, then run it against the rig's own model through OpenCode, with the new server added under `mcp` in a project-local `opencode.json` (`agents/runner.py` cannot attach an external MCP server), and compare answers by string.

---

# Process

## 🚀 High-Level Workflow

Creating a high-quality MCP server involves four main phases:

### Phase 1: Deep Research and Planning

#### 1.1 Understand Modern MCP Design

**API Coverage vs. Workflow Tools:**
Balance comprehensive API endpoint coverage with specialized workflow tools. Workflow tools can be more convenient for specific tasks, while comprehensive coverage gives agents flexibility to compose operations. Performance varies by client—some clients benefit from code execution that combines basic tools, while others work better with higher-level workflows. When uncertain, prioritize comprehensive API coverage.

**Tool Naming and Discoverability:**
Clear, descriptive tool names help agents find the right tools quickly. Use consistent prefixes (e.g., `github_create_issue`, `github_list_repos`) and action-oriented naming.

**Context Management:**
Agents benefit from concise tool descriptions and the ability to filter/paginate results. Design tools that return focused, relevant data. Some clients support code execution which can help agents filter and process data efficiently.

**Actionable Error Messages:**
Error messages should guide agents toward solutions with specific suggestions and next steps.

#### 1.2 Study MCP Protocol Documentation

**Navigate the MCP specification:**

Search the offline mirror first: `platform_docs(query="transports", source="mcp")`. Online only, the sitemap lists every page: `https://modelcontextprotocol.io/sitemap.xml`; fetch a page with the `.md` suffix for markdown (e.g., `https://modelcontextprotocol.io/specification/2026-07-28/index.md`; `specification/draft.md` is the unreleased draft).

Key pages to review:
- Specification overview and architecture
- Transport mechanisms (streamable HTTP, stdio)
- Tool, resource, and prompt definitions

#### 1.3 Study Framework Documentation

**Recommended stack:**
- **Language**: TypeScript (high-quality SDK support and good compatibility in many execution environments e.g. MCPB. Plus AI models are good at generating TypeScript code, benefiting from its broad usage, static typing and good linting tools)
- **Transport**: Streamable HTTP for remote servers, using stateless JSON (simpler to scale and maintain, as opposed to stateful sessions and streaming responses). stdio for local servers.

**Load framework documentation:**

- **MCP Best Practices**: [📋 View Best Practices](./reference/mcp_best_practices.md) - Core guidelines

**For TypeScript (recommended):**
- **TypeScript SDK**: Use `fetch` to load `https://raw.githubusercontent.com/modelcontextprotocol/typescript-sdk/main/README.md`
- [⚡ TypeScript Guide](./reference/node_mcp_server.md) - TypeScript patterns and examples

**For Python:**
- **Python SDK**: Use `fetch` to load `https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/main/README.md`
- [🐍 Python Guide](./reference/python_mcp_server.md) - Python patterns and examples

#### 1.4 Plan Your Implementation

**Understand the API:**
Review the service's API documentation to identify key endpoints, authentication requirements, and data models. Use `web_search` and `fetch` as needed.

**Tool Selection:**
Prioritize comprehensive API coverage. List endpoints to implement, starting with the most common operations.

---

### Phase 2: Implementation

#### 2.1 Set Up Project Structure

See language-specific guides for project setup:
- [⚡ TypeScript Guide](./reference/node_mcp_server.md) - Project structure, package.json, tsconfig.json
- [🐍 Python Guide](./reference/python_mcp_server.md) - Module organization, dependencies

#### 2.2 Implement Core Infrastructure

Create shared utilities:
- API client with authentication
- Error handling helpers
- Response formatting (JSON/Markdown)
- Pagination support

#### 2.3 Implement Tools

For each tool:

**Input Schema:**
- Use Zod (TypeScript) or Pydantic (Python)
- Include constraints and clear descriptions
- Add examples in field descriptions

**Output Schema:**
- Define `outputSchema` where possible for structured data
- Use `structuredContent` in tool responses (TypeScript SDK feature)
- Helps clients understand and process tool outputs

**Tool Description:**
- Concise summary of functionality
- Parameter descriptions
- Return type schema

**Implementation:**
- Async/await for I/O operations
- Proper error handling with actionable messages
- Support pagination where applicable
- Return both text content and structured data when using modern SDKs

**Annotations:**
- `readOnlyHint`: true/false
- `destructiveHint`: true/false
- `idempotentHint`: true/false
- `openWorldHint`: true/false

---

### Phase 3: Review and Test

#### 3.1 Code Quality

Review for:
- No duplicated code (DRY principle)
- Consistent error handling
- Full type coverage
- Clear tool descriptions

#### 3.2 Build and Test

**TypeScript:**
- Run `npm run build` to verify compilation
- Test with MCP Inspector: `npx @modelcontextprotocol/inspector` (pin a version, `@<x.y.z>`, once you have chosen one: unpinned `npx` runs whatever was published last)

**Python:**
- Verify syntax: `python -m py_compile your_server.py`
- Test with MCP Inspector

See language-specific guides for detailed testing approaches and quality checklists.

---

### Phase 4: Create Evaluations

After implementing your MCP server, create comprehensive evaluations to test its effectiveness.

**Load [✅ Evaluation Guide](./reference/evaluation.md) for complete evaluation guidelines.**

#### 4.1 Understand Evaluation Purpose

Use evaluations to test whether LLMs can effectively use your MCP server to answer realistic, complex questions.

#### 4.2 Create 10 Evaluation Questions

To create effective evaluations, follow the process outlined in the evaluation guide:

1. **Tool Inspection**: List available tools and understand their capabilities
2. **Content Exploration**: Use READ-ONLY operations to explore available data
3. **Question Generation**: Create 10 complex, realistic questions
4. **Answer Verification**: Solve each question yourself to verify answers

#### 4.3 Evaluation Requirements

Ensure each question is:
- **Independent**: Not dependent on other questions
- **Read-only**: Only non-destructive operations required
- **Complex**: Requiring multiple tool calls and deep exploration
- **Realistic**: Based on real use cases humans would care about
- **Verifiable**: Single, clear answer that can be verified by string comparison
- **Stable**: Answer won't change over time

#### 4.4 Output Format

Create an XML file with this structure:

```xml
<evaluation>
  <qa_pair>
    <question>Find discussions about AI model launches with animal codenames. One model needed a specific safety designation that uses the format ASL-X. What number X was being determined for the model named after a spotted wild cat?</question>
    <answer>3</answer>
  </qa_pair>
<!-- More qa_pairs... -->
</evaluation>
```

---

# Reference Files

## 📚 Documentation Library

Load these resources as needed during development:

### Core MCP Documentation (Load First)
- **MCP Protocol**: `platform_docs(query=..., source="mcp")` (offline); online, the sitemap at `https://modelcontextprotocol.io/sitemap.xml`, then specific pages with the `.md` suffix
- [📋 MCP Best Practices](./reference/mcp_best_practices.md) - Universal MCP guidelines including:
  - Server and tool naming conventions
  - Response format guidelines (JSON vs Markdown)
  - Pagination best practices
  - Transport selection (streamable HTTP vs stdio)
  - Security and error handling standards

### SDK Documentation (Load During Phase 1/2)
- **Python SDK**: the installed package source (offline); online, fetch `https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/main/README.md` (`main` may be ahead of the pinned version)
- **TypeScript SDK**: Fetch from `https://raw.githubusercontent.com/modelcontextprotocol/typescript-sdk/main/README.md`

### Language-Specific Implementation Guides (Load During Phase 2)
- [🐍 Python Implementation Guide](./reference/python_mcp_server.md) - Complete Python guide (mcp 2.x `MCPServer`) with:
  - Server initialization patterns
  - Pydantic model examples
  - Tool registration with `@mcp.tool`
  - Complete working examples
  - Quality checklist

- [⚡ TypeScript Implementation Guide](./reference/node_mcp_server.md) - Complete TypeScript guide with:
  - Project structure
  - Zod schema patterns
  - Tool registration with `server.registerTool`
  - Complete working examples
  - Quality checklist

### Evaluation Guide (Load During Phase 4)
- [✅ Evaluation Guide](./reference/evaluation.md) - Complete evaluation creation guide with:
  - Question creation guidelines
  - Answer verification strategies
  - XML format specifications
  - Example questions and answers

## Provenance

Imported from [anthropics/skills](https://github.com/anthropics/skills/tree/8a1541c4a3ffa5a20a5a91de0dcf3f0bab1d1ef4/skills/mcp-builder)
(Apache-2.0, © Anthropic, PBC; the licence is `LICENSE.txt` beside this file)
and modified for OpenBeast. Removed `scripts/` (the evaluation harness calls Anthropic's hosted API) and the matching "Running Evaluations" half of `reference/evaluation.md`; added the "In OpenBeast" section; tool names mapped to ours; the Python guide ported to mcp 2.x `MCPServer`; HTTP examples bound to loopback with a Host/Origin check; the secret-eliciting example replaced; offline docs first. The hashes this copy is pinned to:
`skills/REMOTE_PROVENANCE.md`. Editing this file is a re-import.
