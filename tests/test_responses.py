import unittest
from dataclasses import fields

from voice_engineer.commands import LEFT_WHEELS, Compound, Repair, Wheel
from voice_engineer.engineer.results import (
    Failed,
    Failure,
    RefuelSet,
    RefuelToFinishSet,
    RepairSet,
    TyresSet,
)
from voice_engineer.locales import LANGUAGES, Locale, load_locale
from voice_engineer.responses import Responder

ENERGY = RefuelSet(89, 0.76, 67.64)
NO_CHANGE = dict.fromkeys(Wheel)
LEFT_MEDIUM = NO_CHANGE | dict.fromkeys(LEFT_WHEELS, Compound.MEDIUM)


class ResponderTest(unittest.TestCase):
    def check(self, result, russian, english):
        for language, text in (("ru", russian), ("en", english)):
            with self.subTest(language=language):
                self.assertEqual(
                    Responder(load_locale(language)).describe(result), text
                )

    def test_energy(self):
        self.check(
            ENERGY,
            "Энергия 89 процентов, соотношение 0 76, 68 литров.",
            "Energy 89 percent, ratio 0.76, 68 litres.",
        )

    def test_written_energy(self):
        responder = Responder(load_locale("ru"), written=True)
        self.assertEqual(
            responder.describe(RefuelSet(80, 0.76, 60.8)),
            "Энергия 80 процентов, соотношение 0,76, 61 литр.",
        )

    def test_finish(self):
        self.check(
            RefuelToFinishSet(ENERGY, 25, 26.0),
            "89 процентов, 68 литров, до финиша хватает.",
            "89 percent, 68 litres, enough to finish.",
        )
        self.check(
            RefuelToFinishSet(RefuelSet(None, None, 61.0), 22, 22.5),
            "61 литр, до финиша впритык.",
            "61 litres, just enough to finish.",
        )
        self.check(
            RefuelToFinishSet(RefuelSet(100, 0.76, 76.0), 35, 29.9),
            "100 процентов, 76 литров, хватит только на 29 кругов из 35.",
            "100 percent, 76 litres, only enough for 29 laps of 35.",
        )

    def test_tyres(self):
        self.check(TyresSet(NO_CHANGE), "Шины не меняем.", "No tyre change.")
        self.check(
            TyresSet(dict.fromkeys(Wheel, Compound.WET)),
            "Меняем все шины на дождевые.",
            "Changing all tyres to wet.",
        )
        self.check(
            TyresSet(LEFT_MEDIUM | {Wheel.REAR_RIGHT: Compound.HARD}),
            "Меняем левые на медиум, заднюю правую на хард.",
            "Changing lefts to medium, rear right to hard.",
        )
        self.check(
            TyresSet(LEFT_MEDIUM | {Wheel.REAR_RIGHT: Compound.MEDIUM}),
            "Меняем переднюю левую и заднюю левую и заднюю правую на медиум.",
            "Changing front left and rear left and rear right to medium.",
        )

    def test_repairs(self):
        self.check(RepairSet(Repair.NONE), "Ремонта не будет.", "No repairs.")
        self.check(RepairSet(Repair.ALL), "Чиним всё.", "Repairing everything.")
        for language in LANGUAGES:
            responder = Responder(load_locale(language))
            texts = {responder.describe(RepairSet(repair)) for repair in Repair}
            self.assertEqual(len(texts), len(Repair))

    def test_every_failure_has_a_text(self):
        for language in LANGUAGES:
            responder = Responder(load_locale(language))
            self.assertTrue(responder.not_understood())
            self.assertTrue(responder.microphone_failed())
            for reason in Failure:
                self.assertTrue(responder.describe(Failed(reason)))


class LocaleTest(unittest.TestCase):
    def test_languages_have_the_same_keys(self):
        first, *others = map(load_locale, LANGUAGES)
        for other in others:
            for field in fields(Locale):
                value = getattr(first, field.name)
                if isinstance(value, dict) and not field.name.startswith("numbers"):
                    self.assertEqual(value.keys(), getattr(other, field.name).keys())

    def test_words_have_one_meaning(self):
        for language in LANGUAGES:
            locale = load_locale(language)
            words = [word for group in locale.lexicon.values() for word in group]
            words += [word for group in locale.numbers.values() for word in group]
            self.assertEqual(len(words), len(set(words)))

    def test_unknown_language(self):
        with self.assertRaises(ValueError):
            load_locale("de")


if __name__ == "__main__":
    unittest.main()
