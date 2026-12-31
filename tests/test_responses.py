import unittest
from dataclasses import fields

from voice_engineer.commands import LEFT_WHEELS, Compound, Wheel
from voice_engineer.engineer.results import (
    Failed,
    Failure,
    RefuelSet,
    RefuelToFinishSet,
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
                self.assertEqual(Responder(load_locale(language)).describe(result), text)

    def test_energy(self):
        self.check(
            ENERGY,
            "Энергия 89 процентов, соотношение 0 76, 68 литров.",
            "Energy 89 percent, ratio 0.76, 68 litres.",
        )

    def test_finish(self):
        self.check(
            RefuelToFinishSet(RefuelSet(None, None, 68.0), 21, 22.0),
            "Топливо 68 литров. До финиша 21 круг, хватает с запасом.",
            "Fuel 68 litres. 21 laps to the finish, with fuel to spare.",
        )
        self.check(
            RefuelToFinishSet(RefuelSet(None, None, 61.0), 22, 22.5),
            "Топливо 61 литр. До финиша 22 круга, хватает без запаса.",
            "Fuel 61 litres. 22 laps to the finish, with nothing to spare.",
        )
        self.check(
            RefuelToFinishSet(RefuelSet(None, None, 75.0), 35, 29.9),
            "Топливо 75 литров. До финиша не хватит: нужно 35 кругов, а топлива на 29 кругов.",
            "Fuel 75 litres. Not enough to finish: 35 laps to go, fuel for 29 laps.",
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
