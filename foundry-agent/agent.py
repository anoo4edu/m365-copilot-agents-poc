"""Azure AI Foundry agent: "IT Landscape Advisor".

A prompt agent in Azure AI Foundry that uses the Enterprise MCP server (LeanIX + ServiceNow) as a tool.
Read-only tools run automatically; creating a ServiceNow incident requires human approval
(human-in-the-loop), which this CLI asks for in the terminal.

Usage:
  python agent.py deploy                # create / new version of the agent in Foundry
  python agent.py chat                  # interactive chat (multi-turn conversation)
  python agent.py ask "Which apps are at risk?"
  python agent.py publish               # publish the agent to Microsoft 365 Copilot / Teams (optional)
  python agent.py delete                # remove the agent

Auth: DefaultAzureCredential (run `az login` first, with access to the Foundry project).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    MCPTool,
    MCPToolFilter,
    MCPToolRequireApproval,
    PromptAgentDefinition,
)
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

AGENT_NAME = os.environ.get("FOUNDRY_AGENT_NAME", "it-landscape-advisor")
INSTRUCTIONS = (Path(__file__).with_name("instructions.md")).read_text("utf-8")

READ_TOOLS = [
    "leanix_search_applications", "leanix_get_application", "leanix_find_eol_components",
    "servicenow_search_incidents", "servicenow_get_incident", "servicenow_list_changes",
    "assess_application_risk",
]
WRITE_TOOLS = ["servicenow_create_incident"]


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"Missing environment variable {name} (see .env.example)")
    return value


def project_client() -> AIProjectClient:
    return AIProjectClient(endpoint=env("FOUNDRY_PROJECT_ENDPOINT"), credential=DefaultAzureCredential())


def mcp_tool() -> MCPTool:
    kwargs = {}
    # Preferred: a Foundry project connection ("Custom keys" with x-api-key) so the secret isn't in the agent.
    if conn := os.environ.get("FOUNDRY_MCP_CONNECTION_ID", "").strip():
        kwargs["project_connection_id"] = conn
    elif key := os.environ.get("MCP_API_KEY", "").strip():
        kwargs["headers"] = {"x-api-key": key}  # dev shortcut
    return MCPTool(
        server_label="enterprise_it",
        server_url=env("MCP_SERVER_URL"),
        server_description="Contoso enterprise architecture (SAP LeanIX) and IT service management (ServiceNow).",
        allowed_tools=READ_TOOLS + WRITE_TOOLS,
        require_approval=MCPToolRequireApproval(
            never=MCPToolFilter(tool_names=READ_TOOLS),
            always=MCPToolFilter(tool_names=WRITE_TOOLS),
        ),
        **kwargs,
    )


def deploy() -> None:
    with project_client() as project:
        agent = project.agents.create_version(
            agent_name=AGENT_NAME,
            description="Answers questions about the application landscape, technical debt and IT operations.",
            definition=PromptAgentDefinition(
                model=env("FOUNDRY_MODEL_DEPLOYMENT"),
                instructions=INSTRUCTIONS,
                temperature=0.2,
                tools=[mcp_tool()],
            ),
            metadata={"project": "m365-copilot-agents-poc", "owner": "a.malhotra@atsewa.com"},
        )
        print(f"Deployed agent '{agent.name}' version {agent.version}")


def _run_turn(openai, conversation_id: str, user_input, interactive: bool) -> None:
    """Send one turn; loop while the agent asks for MCP approvals."""
    agent_ref = {"agent_reference": {"name": AGENT_NAME, "type": "agent_reference"}}
    response = openai.responses.create(conversation=conversation_id, input=user_input, extra_body=agent_ref)
    while True:
        approvals = [o for o in response.output if o.type == "mcp_approval_request"]
        if not approvals:
            break
        replies = []
        for req in approvals:
            print(f"\n[approval needed] {req.name}({req.arguments})")
            ok = interactive and input("Approve? [y/N] ").strip().lower() == "y"
            replies.append({"type": "mcp_approval_response", "approval_request_id": req.id, "approve": ok})
        response = openai.responses.create(
            conversation=conversation_id, input=replies, extra_body=agent_ref
        )
    for item in response.output:
        if item.type == "mcp_call":
            print(f"  · tool: {item.name}")
    print(f"\nAgent: {response.output_text}\n")


def chat(question: str | None = None) -> None:
    with project_client() as project, project.get_openai_client() as openai:
        conversation = openai.conversations.create()
        if question:
            _run_turn(openai, conversation.id, question, interactive=sys.stdin.isatty())
            return
        print(f"Chatting with '{AGENT_NAME}' (empty line to quit)")
        while (q := input("You: ").strip()):
            _run_turn(openai, conversation.id, q, interactive=True)


def publish() -> None:
    """Optional: make the Foundry agent available in Microsoft 365 Copilot / Teams (personal scope)."""
    with project_client() as project:
        result = project.agents.publish_to_microsoft365(AGENT_NAME, publish_scope="Personal")
        print(result)


def delete() -> None:
    with project_client() as project:
        project.agents.delete(AGENT_NAME)
        print(f"Deleted agent '{AGENT_NAME}'")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "chat"
    if cmd == "deploy":
        deploy()
    elif cmd == "chat":
        chat()
    elif cmd == "ask":
        chat(" ".join(sys.argv[2:]))
    elif cmd == "publish":
        publish()
    elif cmd == "delete":
        delete()
    else:
        sys.exit(__doc__)
