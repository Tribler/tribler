from __future__ import annotations

from unittest.mock import Mock, call, patch

from ipv8.community import Community, CommunitySettings
from ipv8.keyvault.crypto import default_eccrypto
from ipv8.test.base import TestBase
from ipv8.test.mocking.ipv8 import MockIPv8
from pony.orm import db_session

from tribler.core.database.orm_bindings.torrent_metadata import entries_to_chunk
from tribler.core.database.serialization import NULL_KEY, int2time
from tribler.core.database.store import MetadataStore, ObjState


class MockCommunity(Community):
    """
    An empty community.
    """

    community_id = b"\x00" * 20


class TestMetadataStore(TestBase[MockCommunity]):
    """
    Tests for the MetadataStore class.
    """

    def setUp(self) -> None:
        """
        Create a single node and its metadata store.
        """
        super().setUp()
        self.initialize(MockCommunity, 1)
        self.metadata_store = MetadataStore(":memory:", self.private_key(0), check_tables=False)

    def create_node(self, settings: CommunitySettings | None = None, create_dht: bool = False,
                    enable_statistics: bool = False) -> MockIPv8:
        """
        Create a node with a curve25519 key.
        """
        return MockIPv8("curve25519", MockCommunity, settings, create_dht, enable_statistics)

    @db_session
    def test_squash_mdblobs(self) -> None:
        """
        Test if mdblobs can be squashed and processed again.
        """
        md_list = [
            self.metadata_store.TorrentMetadata(title=f"test torrent {i}", infohash=bytes([i]) * 20,
                                                torrent_date=int2time(i))
            for i in range(10)
        ]
        chunk, _ = entries_to_chunk(md_list, chunk_size=999999999999999)
        titles = [d.title for d in md_list]
        for d in md_list:
            d.delete()

        uncompressed = self.metadata_store.process_compressed_mdblob(chunk, skip_personal_metadata_payload=False)

        self.assertEqual(titles, [d.data["name"] for d in uncompressed])

    @db_session
    def test_squash_mdblobs_multiple_chunks(self) -> None:
        """
        Test if multiple mdblobs can be squashed and processed again.
        """
        md_list = [
            self.metadata_store.TorrentMetadata(title=f"test torrent {i}", infohash=bytes([i]) * 20, id_=i,
                                                torrent_date=int2time(i), timestamp=i)
            for i in range(10)
        ]
        for md in md_list:
            md.public_key = self.metadata_store.my_public_key_bin
            md.signature = md.serialized(self.metadata_store.my_key)[-64:]
        # Test splitting into multiple chunks
        chunks1, index = entries_to_chunk(md_list, chunk_size=1)
        chunks2, _ = entries_to_chunk(md_list, chunk_size=999999999999999, start_index=index)
        titles = [d.title for d in md_list]
        for d in md_list:
            d.delete()

        uncompressed1 = self.metadata_store.process_compressed_mdblob(chunks1, skip_personal_metadata_payload=False)
        uncompressed2 = self.metadata_store.process_compressed_mdblob(chunks2, skip_personal_metadata_payload=False)

        self.assertEqual(titles[:index], [d.data["name"] for d in uncompressed1])
        self.assertEqual(titles[index:], [d.data["name"] for d in uncompressed2])

    @db_session
    def test_process_invalid_compressed_mdblob(self) -> None:
        """
        Test if an invalid compressed mdblob does not crash Tribler.
        """
        self.assertEqual([], self.metadata_store.process_compressed_mdblob(b"abcdefg"))

    @db_session
    def test_process_forbidden_null_key_payload(self) -> None:
        """
        Test if payloads with NULL keys are not processed.
        """
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0,
                                                 torrent_date=int2time(0), timestamp=0, public_key=NULL_KEY)
        payload = md.payload_class.from_dict(**md.to_dict())

        self.assertEqual([], self.metadata_store.process_payload(payload))

    @db_session
    def test_process_forbidden_type_payload(self) -> None:
        """
        Test if payloads that are not torrent type are not processed.
        """
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0,
                                                 torrent_date=int2time(0), timestamp=0, public_key=NULL_KEY)
        payload = md.payload_class.from_dict(**md.to_dict())
        payload.metadata_type = 9999

        self.assertEqual([], self.metadata_store.process_payload(payload))

    @db_session
    def test_process_external_payload(self) -> None:
        """
        Test if processing an external payload works.
        """
        other_key = default_eccrypto.generate_key("curve25519")
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0, timestamp=0,
                                                 torrent_date=int2time(0), public_key=other_key.key_to_bin())
        payload = md.payload_class.from_signed_blob(md.serialized(other_key))

        # Check if node metadata object is properly created on payload processing
        result, = self.metadata_store.process_payload(payload)
        self.assertEqual(ObjState.NEW_OBJECT, result.obj_state)
        self.assertEqual(md.title, result.data["name"])

        # Check that we flag this as duplicate in case we already know about the local node
        result, = self.metadata_store.process_payload(payload)
        self.assertEqual(ObjState.DUPLICATE_OBJECT, result.obj_state)

    @db_session
    def test_process_external_payload_invalid_sig(self) -> None:
        """
        Test that payloads with an invalid signature are not processed.
        """
        other_key = default_eccrypto.generate_key("curve25519")
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0, timestamp=0,
                                                 torrent_date=int2time(0), public_key=other_key.key_to_bin())
        payload = md.payload_class.from_signed_blob(md.serialized(other_key))
        payload.signature = bytes(127 ^ byte for byte in payload.signature)
        md.delete()

        self.assertEqual([], self.metadata_store.process_payload(payload))

    @db_session
    def test_process_payload_invalid_metadata_type(self) -> None:
        """
        Test if payloads with an invalid metadata type are not processed.
        """
        other_key = default_eccrypto.generate_key("curve25519")
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0, timestamp=0,
                                                 torrent_date=int2time(0), public_key=other_key.key_to_bin())
        payload = md.payload_class.from_signed_blob(md.serialized(other_key))
        payload.metadata_type = -1
        md.delete()

        self.assertEqual([], self.metadata_store.process_payload(payload))

    @db_session
    def test_process_payload_skip_personal(self) -> None:
        """
        Test if payloads with our own signature are not processed.
        """
        md = self.metadata_store.TorrentMetadata(title="test torrent", infohash=b"\x01" * 20, id_=0, timestamp=0,
                                                 torrent_date=int2time(0), public_key=self.key_bin(0))
        payload = md.payload_class.from_signed_blob(md.serialized(self.private_key(0)))
        md.delete()

        self.assertEqual([], self.metadata_store.process_payload(payload))

    @db_session
    def test_process_payload_ffa(self) -> None:
        """
        Test if FFA entries are correctly added.
        """
        infohash = b"1" * 20
        ffa_title = "abcabc"
        ffa_torrent = self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": infohash, "title": ffa_title})
        ffa_payload = self.metadata_store.TorrentMetadata.payload_class.from_signed_blob(ffa_torrent.serialized())
        ffa_torrent.delete()

        # Assert that FFA is never added to DB if there is already a signed entry with the same infohash
        signed_md = self.metadata_store.TorrentMetadata(infohash=infohash, title="")
        self.metadata_store.TorrentMetadata.payload_class.from_signed_blob(signed_md.serialized())
        self.assertEqual([], self.metadata_store.process_payload(ffa_payload))
        self.assertIsNone(self.metadata_store.TorrentMetadata.get(title=ffa_title))
        signed_md.delete()

        # Add an FFA from the payload
        result = self.metadata_store.process_payload(ffa_payload)[0]
        self.assertEqual(ObjState.NEW_OBJECT, result.obj_state)
        self.assertIsNotNone(self.metadata_store.TorrentMetadata.get(title=ffa_title))
        self.assertEqual([], self.metadata_store.process_payload(ffa_payload))

    @db_session
    def test_ffa_with_tracker_info(self) -> None:
        """
        Test if FFA entries are correctly added when they have tracker_info.
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"1" * 20,
                                                               "title": "abcabc",
                                                               "tracker_info_list": [b"http://tracker/announce"]})

    @db_session
    def test_get_entries_query_sort_by_size(self) -> None:
        """
        Test if entries are properly sorted by size.
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xab" * 20, "title": "abc", "size": 20})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xcd" * 20, "title": "def", "size": 1})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xef" * 20, "title": "ghi", "size": 10})

        ordered1, ordered2, ordered3 = self.metadata_store.get_entries_query(sort_by="size", sort_desc=True)[:]
        self.assertEqual(20, ordered1.size)
        self.assertEqual(10, ordered2.size)
        self.assertEqual(1, ordered3.size)

    @db_session
    def test_get_entries_query_deprecated(self) -> None:
        """
        Test if the get entries query ignores invalid arguments.
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xab" * 20, "title": "abc", "size": 20})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xcd" * 20, "title": "def", "size": 1})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xef" * 20, "title": "ghi", "size": 10})

        ordered1, ordered2, ordered3 = self.metadata_store.get_entries_query(sort_by="size", sort_desc=True,
                                                                             exclude_deleted="1")[:]
        self.assertEqual(20, ordered1.size)
        self.assertEqual(10, ordered2.size)
        self.assertEqual(1, ordered3.size)

    @db_session
    def test_get_entries_query_tags(self) -> None:
        """
        Test if entries can be fetched by partial tags.
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xab" * 20, "title": "abc", "size": 3,
                                                               "tags": "tag1,tag4,tag2"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xcd" * 20, "title": "def", "size": 2,
                                                               "tags": "tag2,tag3"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xef" * 20, "title": "ghi", "size": 1,
                                                               "tags": "tag4,tag3"})

        ordered1, ordered2 = self.metadata_store.get_entries_query(sort_by="size", tags=["tag4"])[:]
        self.assertEqual(3, ordered1.size)
        self.assertEqual(1, ordered2.size)

    @db_session
    def test_get_entries_query_category(self) -> None:
        """
        Test if entries can be fetched by category (single tag).
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xab" * 20, "title": "abc", "size": 3,
                                                               "tags": "tag1,tag4,tag2"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xcd" * 20, "title": "def", "size": 2,
                                                               "tags": "tag2,tag3"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xef" * 20, "title": "ghi", "size": 1,
                                                               "tags": "tag4,tag3"})

        ordered1, ordered2 = self.metadata_store.get_entries_query(sort_by="size", tags=["tag2"])[:]
        self.assertEqual(3, ordered1.size)
        self.assertEqual(2, ordered2.size)

    @db_session
    def test_get_entries_query_tags_multiple(self) -> None:
        """
        Test if entries can be fetched by multiple tags.
        """
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xab" * 20, "title": "abc", "size": 3,
                                                               "tags": "tag1,tag4,tag2"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xcd" * 20, "title": "def", "size": 2,
                                                               "tags": "tag2,tag3"})
        self.metadata_store.TorrentMetadata.add_ffa_from_dict({"infohash": b"\xef" * 20, "title": "ghi", "size": 1,
                                                               "tags": "tag4,tag3"})

        ordered1, = self.metadata_store.get_entries_query(sort_by="size", tags=["tag1", "tag2"])[:]
        self.assertEqual(3, ordered1.size)

    def test_fast_integrity_check_no_remove(self) -> None:
        """
        Check that we detect a random file as broken.
        """
        self.metadata_store.db_path = __file__

        self.assertTrue(self.metadata_store.fast_integrity_check(False))

    def test_fast_integrity_check_remove(self) -> None:
        """
        Check that we detect a random file as broken and remove it.
        """
        self.metadata_store.db_path = __file__

        with patch("os.remove", Mock()) as remove_mock:
            self.assertTrue(self.metadata_store.fast_integrity_check(True))
        self.assertEqual(call(__file__), remove_mock.call_args)

    def test_fast_integrity_check_non_existent(self) -> None:
        """
        Check that we don't detect a non-existent file as broken.
        """
        self.metadata_store.db_path = "\\thisfiledoesntexistanywhere"

        self.assertFalse(self.metadata_store.fast_integrity_check(False))

    def test_fast_integrity_check_malformed(self) -> None:
        """
        Check that we detect a malformed db file as broken and remove it.
        """
        self.metadata_store.db_path = __file__
        cursor_mock = Mock(fetchall=Mock(return_value=[("""*** in database main ***
On tree page 4615 cell 194: Offset 40680 out of range 832..4092
On tree page 158 cell 8: Offset 20922 out of range 918..4092
On tree page 3142 cell 3: Rowid 11077 out of order
Fragmentation of 1 bytes reported as 0 on page 3142
On tree page 6345 cell 127: Offset 6770 out of range 482..4092
On tree page 2895 cell 260: Offset 32226 out of range 1240..4092
On tree page 7257 cell 29: Extends off end of page
Multiple uses for byte 3460 of page 7294""", ), ("database disk image is malformed", )]))
        sqlite_connect_mock = Mock(return_value=Mock(cursor=Mock(return_value=cursor_mock)))

        with patch("sqlite3.connect", sqlite_connect_mock):
            self.assertTrue(self.metadata_store.fast_integrity_check(False))

    @db_session
    def test_apply_sort_by_option_asc(self) -> None:
        """
        Test if we can sort in ascending order.
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, None, sort_desc=False)

        self.assertIn('ORDER BY "g"."rowid"', out.get_sql())
        self.assertNotIn("DESC", out.get_sql())

    @db_session
    def test_apply_sort_by_option_desc(self) -> None:
        """
        Test if we can sort in descending order.
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, None, sort_desc=True)

        self.assertIn('ORDER BY "g"."rowid" DESC', out.get_sql())

    @db_session
    def test_apply_sort_by_option_health(self) -> None:
        """
        Test if we can sort by special health (uppercase).
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, "HEALTH", False)

        self.assertIn('ORDER BY "torrentstate"."seeders", "torrentstate"."leechers", "g"."rowid"', out.get_sql())

    @db_session
    def test_apply_sort_by_option_raw_health(self) -> None:
        """
        Test if we can sort by non-special health (lowercase).
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, "health", False)

        self.assertIn('ORDER BY g.health COLLATE NOCASE, "g"."rowid"', out.get_sql())

    @db_session
    def test_apply_sort_by_option_size(self) -> None:
        """
        Test if we can sort by special size.
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, "size", False)

        self.assertIn('ORDER BY "g"."size", "g"."rowid"', out.get_sql())

    @db_session
    def test_apply_sort_by_option_private(self) -> None:
        """
        Test if we ignore sorting by private columns.
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, "id_", False)

        self.assertNotIn("id_", "\n".join(out.get_sql().split("\n")[1:]))

    @db_session
    def test_apply_sort_by_option_junk(self) -> None:
        """
        Test if we ignore sorting by junk columns.
        """
        q = self.metadata_store.TorrentMetadata.select(lambda g: True)

        out = self.metadata_store.apply_sort_by_option(q, "(SELECT * FROM ChannelNode)", False)

        self.assertNotIn("(SELECT * FROM ChannelNode)", "\n".join(out.get_sql().split("\n")[1:]))
