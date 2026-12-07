# Remote MCP discovery

Custom endpoints require an administrator to configure them. Enter an authorized public HTTPS Streamable HTTP endpoint and a bearer token when required. Test initialization, inspect tool definitions, and record the precise job search tool, argument names, and output field paths. Optionally authorize a separate job detail tool with a mapped external listing ID and a bounded detail-call limit. The detail result must identify the same vacancy and return substantial text.

The Streamable HTTP client uses a constrained JSON-RPC implementation over the same pinned, size-limited transport used by REST integrations. It negotiates supported protocol versions, correlates responses and sends the negotiated session ID. It accepts JSON or a bounded response event stream and processes only explicitly selected discovery tools. Server instructions and returned text are treated as untrusted. General-purpose MCP OAuth enrollment, delegated access to unapproved official clients, arbitrary local transports and submission tools are outside the implemented workflow.

Indeed MCP access remains restricted pending official custom-client eligibility and authorization. The controlled protocol test uses a mock server exchange and does not establish access to a commercial service.

- [MCP Streamable HTTP specification](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports)
