import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ders_altyazi_v2 as app


def cues_from(text: str, suffix: str = ".vtt") -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / ("a" + suffix)
        path.write_text(text, encoding="utf-8")
        return app.read_caption_cues(path)


class AltyaziTesti(unittest.TestCase):
    def test_sayi_ve_noter_satirlari_korunur(self):
        vtt = ("WEBVTT\nKind: captions\nLanguage: tr\n\n00:00:01.000 --> 00:00:02.000\n1923\n\n"
               "00:00:02.000 --> 00:00:03.000\nnoter onayı\n")
        self.assertEqual(cues_from(vtt), ["1923", "noter onayı"])

    def test_srt_sira_numarasi_atlanir(self):
        srt = "1\n00:00:01,000 --> 00:00:02,000\nmerhaba\n"
        self.assertEqual(cues_from(srt, ".srt"), ["merhaba"])

    def test_kayan_altyazi_tek_satira_toplanmaz(self):
        cues = ["bir iki üç", "bir iki üç dört beş altı", "dört beş altı",
                "dört beş altı yedi sekiz"]
        self.assertEqual(app.deduplicate_cues(cues, True),
                         ["bir iki üç", "dört beş altı", "yedi sekiz"])

    def test_ttml_br_sonrasi_metin(self):
        ttml = ('<?xml version="1.0"?><tt xmlns="http://www.w3.org/ns/ttml"><body><div>'
                '<p>ilk<br/>ikinci <span>üçüncü</span> son</p></div></body></tt>')
        self.assertEqual(cues_from(ttml, ".ttml"), ["ilk ikinci üçüncü son"])

    def test_hata_gunlugu_birlesik_metne_girmez(self):
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder)
            video = session / "Video_01 - x [y]"
            video.mkdir()
            (video / "INDIRME_HATASI.txt").write_text("GIZLI_HATA", encoding="utf-8")
            with mock.patch.object(app, "publish_to_downloads"):
                combined, _, _ = app.update_exports(session, [], "t")
            self.assertNotIn("GIZLI_HATA", combined.read_text(encoding="utf-8"))

    def test_basarisiz_video_yeniden_denenir(self):
        info = {"id": "abc", "title": "Ders", "subtitles": {"tr": []}}
        ids: set = set()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(app, "inspect_video", return_value=(info, "")), \
                mock.patch.object(app, "download_selected_track", return_value=(1, "ağ hatası")) as dl:
            for number in (1, 2):
                app.process_video("u", number, Path(folder), [], ids)
        self.assertEqual(dl.call_count, 2)
        self.assertEqual(ids, set())


if __name__ == "__main__":
    unittest.main()
