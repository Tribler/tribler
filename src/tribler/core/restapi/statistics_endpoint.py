from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

import ipv8_rust_tunnels
from aiohttp import web
from aiohttp_apispec import docs, json_schema
from ipv8.REST.schema import schema
from ipv8_rust_tunnels import NotOpenError
from marshmallow.fields import Integer, String

from tribler.core.restapi.rest_endpoint import HTTP_NOT_FOUND, MAX_REQUEST_SIZE, RESTEndpoint, RESTResponse

if TYPE_CHECKING:

    from tribler.core.content_discovery.community import ContentDiscoveryCommunity
    from tribler.core.session import Session
    from tribler.core.tunnel.community import TriblerTunnelCommunity


class Socks5StatsDict(TypedDict):
    """
    Socks5 statistics entry.
    """

    hops: int
    sessions: int
    associates: list[int] | None


class LibtorrentSessionStatsDict(TypedDict):
    """
    Statistics for a single libtorrent session.
    """

    recv_bytes: int
    sent_bytes: int
    dht_recv_bytes: int
    dht_sent_bytes: int
    tracker_recv_bytes: int
    tracker_sent_bytes: int
    payload_recv_bytes: int
    payload_sent_bytes: int
    hops: int


class LibtorrentStatsDict(TypedDict):
    """
    Statistics for the entirety of libtorrent.
    """

    sessions: list[LibtorrentSessionStatsDict]
    total_recv_bytes: int
    total_sent_bytes: int


class TriblerStatsDict(TypedDict):
    """
    Tribler statistics.
    """

    peers: NotRequired[int]
    db_size: NotRequired[int]
    num_torrents: NotRequired[int]
    endpoint_version: NotRequired[str | None]
    socks5_sessions: NotRequired[list[Socks5StatsDict]]
    libtorrent: NotRequired[LibtorrentStatsDict]


class StatisticsEndpoint(RESTEndpoint):
    """
    This endpoint is responsible for handing requests regarding statistics in Tribler.
    """

    path = "/api/statistics"

    def __init__(self, middlewares: tuple = (), client_max_size: int = MAX_REQUEST_SIZE) -> None:
        """
        Create a new statistics endpoint.
        """
        super().__init__(middlewares, client_max_size)
        self.session: Session | None = None
        self.content_discovery_community: ContentDiscoveryCommunity | None = None
        self.tunnel_community: TriblerTunnelCommunity | None = None

        self.app.add_routes([web.get("/tribler", self.get_tribler_stats),
                             web.get("/ipv8", self.get_ipv8_stats),
                             web.put("/dirspace", self.get_dirspace_stats)])

    @docs(
        tags=["General"],
        summary="Return general statistics of Tribler.",
        responses={
            200: {
                "schema": schema(TriblerStatisticsResponse={
                    "tribler_statistics": schema(TriblerStatistics={
                        "database_size": Integer,
                        "torrent_queue_stats": [
                            schema(TorrentQueueStats={
                                "failed": Integer,
                                "total": Integer,
                                "type": String,
                                "pending": Integer,
                                "success": Integer
                            })
                        ],
                    })
                })
            }
        }
    )
    def get_tribler_stats(self, _: web.Request) -> RESTResponse:
        """
        Return general statistics of Tribler.
        """
        stats_dict: TriblerStatsDict = TriblerStatsDict()

        if self.session and self.content_discovery_community:
            stats_dict["peers"] = len(self.content_discovery_community.get_peers())

        if self.session and self.session.mds:
            stats_dict.update({"db_size": self.session.mds.get_db_file_size(),
                               "num_torrents": self.session.mds.get_num_torrents()})

        if self.session and self.session.download_manager:
            lt_stats: LibtorrentStatsDict = LibtorrentStatsDict(
                sessions=[],
                total_recv_bytes=0,
                total_sent_bytes=0
            )
            for hops, stats in self.session.download_manager.session_stats.items():
                lt_stats["sessions"].append({
                    "recv_bytes": stats.get("net.recv_bytes", 0),
                    "sent_bytes": stats.get("net.sent_bytes", 0),
                    "dht_recv_bytes": stats.get("dht.dht_bytes_in", 0),
                    "dht_sent_bytes": stats.get("dht.dht_bytes_out", 0),
                    "tracker_recv_bytes": stats.get("net.recv_tracker_bytes", 0),
                    "tracker_sent_bytes": stats.get("net.sent_tracker_bytes", 0),
                    "payload_recv_bytes": stats.get("net.recv_payload_bytes", 0),
                    "payload_sent_bytes": stats.get("net.sent_payload_bytes", 0),
                    "hops": hops
                })
            lt_stats["total_recv_bytes"] = sum([s["recv_bytes"] for s in lt_stats["sessions"]])
            lt_stats["total_sent_bytes"] = sum([s["sent_bytes"] for s in lt_stats["sessions"]])
            stats_dict["libtorrent"] = lt_stats

        if self.tunnel_community and self.tunnel_community.engine:
            stats_dict["socks5_sessions"] = cast(
                "list[Socks5StatsDict]",
                self.tunnel_community.engine.get_socks5_statistics()
            )

        version = ipv8_rust_tunnels.__version__
        stats_dict["endpoint_version"] = "git" if version == "0.1.0" else version

        return RESTResponse({"tribler_statistics": stats_dict})

    @docs(
        tags=["General"],
        summary="Return general statistics of IPv8.",
        responses={
            200: {
                "schema": schema(IPv8StatisticsResponse={
                    "ipv8_statistics": schema(IPv8Statistics={
                        "total_up": Integer,
                        "total_down": Integer
                    })
                })
            }
        }
    )
    def get_ipv8_stats(self, _: web.Request) -> RESTResponse:
        """
        Return general statistics of IPv8.
        """
        stats_dict = {}
        if self.session and self.session.rust_endpoint:
            try:
                _, bytes_up, _, bytes_down, _ = self.session.rust_endpoint.get_socket_statistics()
                stats_dict = {
                    "total_up": bytes_up,
                    "total_down": bytes_down,
                }
            except NotOpenError:
                pass
        return RESTResponse({"ipv8_statistics": stats_dict})

    @docs(
        tags=["General"],
        summary="Return disk space statistics for a given directory.",
        responses={
            200: {
                "schema": schema(DirspaceStatsRequest={
                    "statistics": schema(DirspaceStats={
                        "total": Integer,
                        "used": Integer,
                        "free": Integer
                    })
                })
            }
        }
    )
    @json_schema(schema(DirspaceStatsRequestBody={"directory": String}))
    async def get_dirspace_stats(self, request: web.Request) -> RESTResponse:
        """
        Return disk space statistics for a given directory.

        This method fits the download logic: if the given directory does not exist, the folder is created. So, to
        account for future folders, this method returns the stats for the first parent folder of the given folder
        if it does not exist (yet).
        """
        if not self.session:
            return RESTResponse({"error": {"handled": True, "message": "Session was not initialized!"}},
                                status=HTTP_NOT_FOUND)
        directory = (await request.json()).get("directory")
        if not directory:
            directory = self.session.config.get("libtorrent/download_defaults/saveas")
        path_parts = Path(directory).parts
        while path_parts:
            try:
                usage = shutil.disk_usage(os.path.join(*path_parts))
                return RESTResponse({"statistics": {"total": usage.total, "used": usage.used, "free": usage.free}})
            except FileNotFoundError:
                path_parts = path_parts[:-1]
        return RESTResponse({"error": {"handled": True, "message": "No stats for directory!"}},
                            status=HTTP_NOT_FOUND)
