#!/usr/bin/env python3.11
"""
Claude Continuity MCP Server
Manages conversation states and project continuity across Claude sessions
"""

import json
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any
import logging

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stderr)]
)
logger = logging.getLogger('claude-continuity')

# Add MCP SDK to path if needed
try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
except ImportError:
    logger.info("Installing MCP SDK...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "mcp"])
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent

# Configuration
STATES_DIR = Path.home() / ".claude_states"
STATES_DIR.mkdir(exist_ok=True)

class ClaudeContinuityServer:
    def __init__(self):
        self.server = Server("claude-continuity")
        self.setup_handlers()
        logger.info(f"Claude Continuity Server initialized with states dir: {STATES_DIR}")
    
    def setup_handlers(self):
        @self.server.list_tools()
        async def list_tools() -> List[Tool]:
            return [
                Tool(
                    name="save_project_state",
                    description="Save the current project state and conversation context",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "project_name": {
                                "type": "string",
                                "description": "Name of the project (will be converted to folder name)"
                            },
                            "state": {
                                "type": "object",
                                "description": "Current state object containing all relevant project data"
                            },
                            "summary": {
                                "type": "string",
                                "description": "Human-readable summary of current progress"
                            },
                            "context": {
                                "type": "object",
                                "description": "Additional context like files, dependencies, issues",
                                "properties": {
                                    "files_modified": {"type": "array", "items": {"type": "string"}},
                                    "issues": {"type": "array", "items": {"type": "string"}},
                                    "next_steps": {"type": "array", "items": {"type": "string"}},
                                    "dependencies": {"type": "array", "items": {"type": "string"}}
                                }
                            }
                        },
                        "required": ["project_name", "state"]
                    }
                ),
                Tool(
                    name="load_project_state",
                    description="Load a saved project state to resume work",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "project_name": {
                                "type": "string",
                                "description": "Name of the project to load"
                            }
                        },
                        "required": ["project_name"]
                    }
                ),
                Tool(
                    name="list_active_projects",
                    description="List all active projects with saved states",
                    input_schema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                Tool(
                    name="get_project_summary",
                    description="Get a summary of a project's current state without loading full state",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "project_name": {
                                "type": "string",
                                "description": "Name of the project"
                            }
                        },
                        "required": ["project_name"]
                    }
                ),
                Tool(
                    name="delete_project_state",
                    description="Delete a project state (use with caution)",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "project_name": {
                                "type": "string",
                                "description": "Name of the project to delete"
                            },
                            "confirm": {
                                "type": "boolean",
                                "description": "Must be true to confirm deletion"
                            }
                        },
                        "required": ["project_name", "confirm"]
                    }
                ),
                Tool(
                    name="update_project_context",
                    description="Update just the context/metadata of a project without changing main state",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "project_name": {
                                "type": "string",
                                "description": "Name of the project"
                            },
                            "context_update": {
                                "type": "object",
                                "description": "Context fields to update"
                            }
                        },
                        "required": ["project_name", "context_update"]
                    }
                )
            ]
        
        @self.server.call_tool()
        async def call_tool(name: str, arguments: Dict[str, Any]) -> List[TextContent]:
            logger.info(f"Tool called: {name} with args: {arguments}")
            
            if name == "save_project_state":
                return await self.save_project_state(
                    arguments["project_name"],
                    arguments["state"],
                    arguments.get("summary", ""),
                    arguments.get("context", {})
                )
            elif name == "load_project_state":
                return await self.load_project_state(arguments["project_name"])
            elif name == "list_active_projects":
                return await self.list_active_projects()
            elif name == "get_project_summary":
                return await self.get_project_summary(arguments["project_name"])
            elif name == "delete_project_state":
                return await self.delete_project_state(
                    arguments["project_name"],
                    arguments.get("confirm", False)
                )
            elif name == "update_project_context":
                return await self.update_project_context(
                    arguments["project_name"],
                    arguments["context_update"]
                )
            else:
                return [TextContent(type="text", text=f"Unknown tool: {name}")]
    
    async def save_project_state(self, project_name: str, state: Dict, summary: str, context: Dict) -> List[TextContent]:
        """Save project state to disk"""
        try:
            # Sanitize project name for folder
            safe_name = project_name.replace(" ", "-").replace("/", "-").lower()
            project_dir = STATES_DIR / safe_name
            project_dir.mkdir(exist_ok=True)
            
            # Save main state
            state_file = project_dir / "state.json"
            state_data = {
                "project_name": project_name,
                "state": state,
                "summary": summary,
                "context": context,
                "updated_at": datetime.now().isoformat(),
                "version": 1
            }
            
            # Backup previous state if exists
            if state_file.exists():
                backup_file = project_dir / f"state.backup.{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                with open(state_file, "r") as f:
                    backup_data = json.load(f)
                with open(backup_file, "w") as f:
                    json.dump(backup_data, f, indent=2)
            
            # Write new state
            with open(state_file, "w") as f:
                json.dump(state_data, f, indent=2)
            
            # Write summary file for quick access
            summary_file = project_dir / "summary.txt"
            with open(summary_file, "w") as f:
                f.write(f"Project: {project_name}\n")
                f.write(f"Updated: {datetime.now().isoformat()}\n")
                f.write(f"Summary: {summary}\n")
                if context:
                    f.write("\nContext:\n")
                    f.write(json.dumps(context, indent=2))
            
            logger.info(f"Saved state for project '{project_name}' to {project_dir}")
            
            return [TextContent(
                type="text",
                text=f"✅ Saved state for project '{project_name}'\nLocation: {project_dir}\nSummary: {summary}"
            )]
        except Exception as e:
            logger.error(f"Error saving project state: {e}")
            return [TextContent(
                type="text",
                text=f"❌ Error saving project state: {str(e)}"
            )]
    
    async def load_project_state(self, project_name: str) -> List[TextContent]:
        """Load project state from disk"""
        try:
            safe_name = project_name.replace(" ", "-").replace("/", "-").lower()
            project_dir = STATES_DIR / safe_name
            state_file = project_dir / "state.json"
            
            if not state_file.exists():
                # Try to find by partial match
                possible_dirs = [d for d in STATES_DIR.iterdir() if d.is_dir() and safe_name in d.name]
                if possible_dirs:
                    project_dir = possible_dirs[0]
                    state_file = project_dir / "state.json"
                else:
                    return [TextContent(
                        type="text",
                        text=f"❌ No saved state found for project '{project_name}'\nSearched in: {STATES_DIR}"
                    )]
            
            with open(state_file, "r") as f:
                state_data = json.load(f)
            
            result = f"📂 Loaded project: {state_data['project_name']}\n"
            result += f"Last updated: {state_data['updated_at']}\n"
            result += f"Summary: {state_data.get('summary', 'No summary')}\n\n"
            result += "State:\n" + json.dumps(state_data['state'], indent=2)
            
            if state_data.get('context'):
                result += "\n\nContext:\n" + json.dumps(state_data['context'], indent=2)
            
            logger.info(f"Loaded state for project '{project_name}'")
            
            return [TextContent(type="text", text=result)]
        except Exception as e:
            logger.error(f"Error loading project state: {e}")
            return [TextContent(
                type="text",
                text=f"❌ Error loading project state: {str(e)}"
            )]
    
    async def list_active_projects(self) -> List[TextContent]:
        """List all projects with saved states"""
        try:
            projects = []
            for project_dir in STATES_DIR.iterdir():
                if project_dir.is_dir() and not project_dir.name.startswith('.'):
                    state_file = project_dir / "state.json"
                    if state_file.exists():
                        try:
                            with open(state_file, "r") as f:
                                state_data = json.load(f)
                            projects.append({
                                "name": state_data.get("project_name", project_dir.name),
                                "updated": state_data.get("updated_at", "Unknown"),
                                "summary": state_data.get("summary", "No summary"),
                                "dir": project_dir.name
                            })
                        except:
                            projects.append({
                                "name": project_dir.name,
                                "updated": "Error reading",
                                "summary": "Could not read state file",
                                "dir": project_dir.name
                            })
            
            if not projects:
                return [TextContent(
                    type="text",
                    text="📭 No active projects found"
                )]
            
            result = f"📚 Active Projects ({len(projects)}):\n\n"
            for p in sorted(projects, key=lambda x: x["updated"], reverse=True):
                result += f"• **{p['name']}** (/{p['dir']})\n"
                result += f"  Updated: {p['updated']}\n"
                result += f"  Summary: {p['summary']}\n\n"
            
            return [TextContent(type="text", text=result)]
        except Exception as e:
            logger.error(f"Error listing projects: {e}")
            return [TextContent(
                type="text",
                text=f"❌ Error listing projects: {str(e)}"
            )]
    
    async def get_project_summary(self, project_name: str) -> List[TextContent]:
        """Get just the summary without loading full state"""
        try:
            safe_name = project_name.replace(" ", "-").replace("/", "-").lower()
            project_dir = STATES_DIR / safe_name
            summary_file = project_dir / "summary.txt"
            
            if summary_file.exists():
                with open(summary_file, "r") as f:
                    content = f.read()
                return [TextContent(type="text", text=content)]
            else:
                # Fall back to loading from state.json
                state_file = project_dir / "state.json"
                if state_file.exists():
                    with open(state_file, "r") as f:
                        state_data = json.load(f)
                    result = f"Project: {state_data['project_name']}\n"
                    result += f"Updated: {state_data['updated_at']}\n"
                    result += f"Summary: {state_data.get('summary', 'No summary')}"
                    return [TextContent(type="text", text=result)]
                else:
                    return [TextContent(
                        type="text",
                        text=f"❌ No summary found for project '{project_name}'"
                    )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=f"❌ Error getting summary: {str(e)}"
            )]
    
    async def delete_project_state(self, project_name: str, confirm: bool) -> List[TextContent]:
        """Delete a project state"""
        if not confirm:
            return [TextContent(
                type="text",
                text="⚠️ Deletion not confirmed. Set confirm=true to delete"
            )]
        
        try:
            safe_name = project_name.replace(" ", "-").replace("/", "-").lower()
            project_dir = STATES_DIR / safe_name
            
            if project_dir.exists():
                import shutil
                # Move to trash instead of deleting
                trash_dir = STATES_DIR / ".trash"
                trash_dir.mkdir(exist_ok=True)
                trash_dest = trash_dir / f"{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                shutil.move(str(project_dir), str(trash_dest))
                
                return [TextContent(
                    type="text",
                    text=f"🗑️ Moved project '{project_name}' to trash\nLocation: {trash_dest}"
                )]
            else:
                return [TextContent(
                    type="text",
                    text=f"❌ Project '{project_name}' not found"
                )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=f"❌ Error deleting project: {str(e)}"
            )]
    
    async def update_project_context(self, project_name: str, context_update: Dict) -> List[TextContent]:
        """Update just the context without touching main state"""
        try:
            safe_name = project_name.replace(" ", "-").replace("/", "-").lower()
            project_dir = STATES_DIR / safe_name
            state_file = project_dir / "state.json"
            
            if not state_file.exists():
                return [TextContent(
                    type="text",
                    text=f"❌ Project '{project_name}' not found"
                )]
            
            with open(state_file, "r") as f:
                state_data = json.load(f)
            
            # Update context
            if "context" not in state_data:
                state_data["context"] = {}
            state_data["context"].update(context_update)
            state_data["updated_at"] = datetime.now().isoformat()
            
            # Save updated state
            with open(state_file, "w") as f:
                json.dump(state_data, f, indent=2)
            
            return [TextContent(
                type="text",
                text=f"✅ Updated context for project '{project_name}'"
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=f"❌ Error updating context: {str(e)}"
            )]
    
    async def run(self):
        """Run the MCP server"""
        logger.info("Starting Claude Continuity MCP Server...")
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )

# Main entry point
if __name__ == "__main__":
    import asyncio
    server = ClaudeContinuityServer()
    asyncio.run(server.run())
