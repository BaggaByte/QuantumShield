"""Disposable Compose fixture only. Exercise concurrent rooms through the local web container."""
import asyncio
from contextlib import AsyncExitStack
import json

import httpx
import websockets


async def main():
    async with httpx.AsyncClient(base_url="http://frontend", trust_env=False) as client:
        async def count():
            response = await client.get("/health")
            response.raise_for_status()
            return response.json()["rooms_active"]

        assert await count() == 0
        responses = await asyncio.gather(*(client.post("/rooms") for _ in range(8)))
        rooms = [response.raise_for_status().json()["room_id"] for response in responses]
        assert len(set(rooms)) == 8
        async with AsyncExitStack() as stack:
            async def join(room):
                connection = await stack.enter_async_context(websockets.connect(
                    f"ws://frontend/ws/room/{room}", origin="http://127.0.0.1:5173",
                    open_timeout=5, close_timeout=3))
                hello = json.loads(await asyncio.wait_for(connection.recv(), timeout=5))
                assert hello["type"] == "room_joined" and hello["room_id"] == room
                assert hello["push_token"] and all("push_token" not in p for p in hello["participants"])
                return hello["role"]

            assert set(await asyncio.gather(*(join(room) for room in rooms))) == {"hub"}
            assert set(await asyncio.gather(*(join(room) for room in rooms))) == {"spoke"}
            assert await count() == 8
            for room in rooms:
                info = await client.get(f"/rooms/{room}")
                assert info.json()["participants"] == 2
        for _ in range(50):
            if await count() == 0:
                return
            await asyncio.sleep(0.1)
        raise AssertionError("Room capacity was not released")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=60))
