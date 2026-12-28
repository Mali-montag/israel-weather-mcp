import asyncio
import os
from contextlib import AsyncExitStack
from datetime import date

from client import MCPClient
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

MODEL = "gemini-3.5-flash-lite"

class ChatHost:
    def __init__(self):
        self.mcp_clients: list[MCPClient] = [MCPClient("./weather_USA.py"), MCPClient("./weather_Israel.py")]
        self.tool_clients: dict[str, tuple[MCPClient, str]] = {}
        self.clients_connected = False
        self.exit_stack = AsyncExitStack()
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing. Add it to the .env file.")
        # verify=False is for Netfree
        self.gemini = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(client_args={"verify": False}),
        )

    async def connect_mcp_clients(self):
        """Connect all configured MCP clients once."""
        if self.clients_connected:
            return

        for client in self.mcp_clients:
            if client.session is None:
                await client.connect_to_server()

        if not self.mcp_clients:
            raise RuntimeError("No MCP clients are connected")

        self.clients_connected = True

    async def get_available_tools(self) -> list[types.FunctionDeclaration]:
        """Collect tools from all MCP clients and map them back to their owner."""
        await self.connect_mcp_clients()
        self.tool_clients = {}
        available_tools: list[types.FunctionDeclaration] = []

        for client in self.mcp_clients:
            if client.session is None:
                print(f"Warning: MCP client {client.client_name} is not connected, skipping")
                continue

            try:
                response = await client.session.list_tools()
                for tool in response.tools:
                    exposed_name = f"{client.client_name}__{tool.name}"
                    if exposed_name in self.tool_clients:
                        raise RuntimeError(f"Duplicate tool name detected: {exposed_name}")

                    self.tool_clients[exposed_name] = (client, tool.name)
                    available_tools.append(
                        types.FunctionDeclaration(
                            name=exposed_name,
                            description=f"[{client.client_name}] {tool.description}",
                            parameters_json_schema=tool.inputSchema,
                        )
                    )
            except Exception as e:
                print(f"Warning: Failed to get tools from {client.client_name}: {str(e)}")
                continue

        if not available_tools:
            raise RuntimeError("No tools available from any MCP client")

        return available_tools


    async def process_query(self, query: str) -> str:
        """Process a query using Gemini and available tools"""
        messages = [types.Content(role="user", parts=[types.Part(text=query)])]
        available_tools = await self.get_available_tools()
        config = types.GenerateContentConfig(
            # The model does not know today's date, so "tomorrow" needs this line.
            system_instruction=f"Today is {date.today():%A, %d/%m/%Y}.",
            tools=[types.Tool(function_declarations=available_tools)],
        )
        final_text = []

        while True:
            response = self.gemini.models.generate_content(
                model=MODEL,
                contents=messages,
                config=config,
            )

            if not response.candidates or not response.candidates[0].content:
                raise RuntimeError("Gemini returned an empty response, try again")

            # Keep the model's turn exactly as received: Gemini needs it back unchanged.
            model_message = response.candidates[0].content
            messages.append(model_message)
            tool_results = []

            for part in model_message.parts or []:
                if part.text and not part.thought:
                    final_text.append(part.text)

                if not part.function_call:
                    continue

                tool_name = part.function_call.name
                tool_args = part.function_call.args or {}

                if tool_name not in self.tool_clients:
                    raise RuntimeError(f"Unknown tool requested by model: {tool_name}")

                client, original_tool_name = self.tool_clients[tool_name]
                if client.session is None:
                    raise RuntimeError(f"MCP client {client.client_name} is not connected")

                result = await client.session.call_tool(original_tool_name, tool_args)
                final_text.append(f"[Calling tool {tool_name} with args {tool_args}]")
                result_text = "\n".join(c.text for c in result.content if c.type == "text")
                tool_results.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=part.function_call.id,
                            name=tool_name,
                            response={"result": result_text},
                        )
                    )
                )

            if not tool_results:
                break

            messages.append(types.Content(role="user", parts=tool_results))

        return "\n".join(final_text)

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\nMCP Client Started!")
        print("Type your queries or 'quit' to exit.")
        
        while True:
            try:
                query = input("\nQuery: ").strip()
                
                if query.lower() == 'quit':
                    break
                
                response = await self.process_query(query)
                print("\n" + response)
                
            except Exception as e:
                print(f"\nchat_loop Error: {str(e)}")
                
    async def cleanup(self):
        """Clean up resources"""
        for client in reversed(self.mcp_clients):
            await client.cleanup()
        await self.exit_stack.aclose()
        
        
async def main():
    host = ChatHost()
    try:
        await host.chat_loop()
    finally:
        await host.cleanup()
        
if __name__ == "__main__":
    asyncio.run(main())
