import unittest

from voice_engineer.commands import (
    FRONT_WHEELS,
    LEFT_WHEELS,
    RIGHT_WHEELS,
    ChangeTyres,
    Compound,
    KeepTyres,
    RefuelToFinish,
    Repair,
    SetFuel,
    SetRepair,
    SetVirtualEnergy,
    Wheel,
)
from voice_engineer.intents.parser import Parser
from voice_engineer.locales import load_locale

SOFT, MEDIUM, HARD, WET = Compound
FRONT_LEFT = frozenset({Wheel.FRONT_LEFT})
DIAGONAL = frozenset({Wheel.FRONT_LEFT, Wheel.REAR_RIGHT})

PHRASES = {
    "ru": {
        "залей до конца гонки": RefuelToFinish(),
        "топлива до финиша": RefuelToFinish(),
        "энергии до конца гонки": RefuelToFinish(),
        "энергия восемьдесят процентов": SetVirtualEnergy(80),
        "поставь виртуальную энергию на восемьдесят пять": SetVirtualEnergy(85),
        "залей до восьмидесяти пяти процентов": SetVirtualEnergy(85),
        "энергия сто процентов": SetVirtualEnergy(100),
        "энергия 70 процентов": SetVirtualEnergy(70),
        "залей восемьдесят литров": SetFuel(80),
        "топливо сто пять литров": SetFuel(105),
        "залей двенадцать литров": SetFuel(12),
        "поменяй все шины": ChangeTyres(),
        "поменяй шины на медиум": ChangeTyres(compound=MEDIUM),
        "поставь дождевые": ChangeTyres(compound=WET),
        "поменяй левые": ChangeTyres(LEFT_WHEELS),
        "поменяй шины слева на жёсткие": ChangeTyres(LEFT_WHEELS, HARD),
        "поменяй шины слева на жесткие": ChangeTyres(LEFT_WHEELS, HARD),
        "передние мягкие": ChangeTyres(FRONT_WHEELS, SOFT),
        "поменяй переднюю левую": ChangeTyres(FRONT_LEFT),
        "поменяй переднюю левую и заднюю правую": ChangeTyres(DIAGONAL),
        "поменяй переднюю левую заднюю правую": ChangeTyres(DIAGONAL),
        "поменяй передние и задние": ChangeTyres(),
        "поменяй передние задние": ChangeTyres(),
        "поменяй передние и левые": ChangeTyres(FRONT_WHEELS | LEFT_WHEELS),
        "поменяй шины справа и поставь софт": ChangeTyres(RIGHT_WHEELS, SOFT),
        "шины не менять": KeepTyres(),
        "без замены шин": None,
        "оставь шины": KeepTyres(),
        "почини всё": SetRepair(Repair.ALL),
        "почини все повреждения": SetRepair(Repair.ALL),
        "полный ремонт": SetRepair(Repair.ALL),
        "почини кузов и подвеску": SetRepair(Repair.ALL),
        "почини кузов": SetRepair(Repair.BODY),
        "почини подвеску": None,
        "без ремонта": SetRepair(Repair.NONE),
        "не чинить": SetRepair(Repair.NONE),
        "не чини повреждения": SetRepair(Repair.NONE),
        # Not clear enough to act on.
        "ремонт": None,
        "кузов": None,
        "не чини подвеску": None,
        "не меняй ремонт": None,
        "почини все шины": None,
        "почини все почини": None,
        "почини переднюю левую": None,
        "почини всё и залей восемьдесят литров": None,
        "": None,
        "залей": None,
        "шины": None,
        "поменяй": None,
        "до конца гонки": None,
        "меняй конца энергия": None,  # Heard in "у меня кончается энергия".
        "залей восемьдесят": None,
        "восемьдесят": None,
        "энергия сто двадцать процентов": None,
        "энергия восемьдесят двадцать процентов": None,
        "энергия пять восемьдесят процентов": None,
        "энергия десять пять процентов": None,
        "энергия восемьдесят литров": None,
        "не залей восемьдесят литров": None,
        "залей восемьдесят литров и поменяй шины": None,
        "не меняй левые шины": None,
        "оставь медиум": None,
        "поменяй шины на софт и хард": None,
        "поменяй переднюю левую и правую": None,
        "поменяй переднюю левую правую": None,
        "залей [unk] литров": None,
        "поменяй [unk] шины": None,
    },
    "en": {
        "fuel to the end of the race": RefuelToFinish(),
        "fill to finish": RefuelToFinish(),
        "energy eighty percent": SetVirtualEnergy(80),
        "set energy to eighty two percent": SetVirtualEnergy(82),
        # "to" and "two" can be mistaken for each other.
        "set energy two eighty to percent": SetVirtualEnergy(82),
        "set virtual energy to one hundred percent": SetVirtualEnergy(100),
        "fuel eighty four liters": SetFuel(84),
        "fuel one hundred and five litres": None,
        "change all four tyres": ChangeTyres(),
        "set tires to medium": ChangeTyres(compound=MEDIUM),
        "set tires two medium": ChangeTyres(compound=MEDIUM),
        "change left side": ChangeTyres(LEFT_WHEELS),
        "change front left and rear right to hard": ChangeTyres(DIAGONAL, HARD),
        "wets": ChangeTyres(compound=WET),
        "don't change tyres": KeepTyres(),
        "no tires": KeepTyres(),
        "repair everything": SetRepair(Repair.ALL),
        "repair all damage": SetRepair(Repair.ALL),
        "repair the body and the suspension": SetRepair(Repair.ALL),
        "repair the bodywork": SetRepair(Repair.BODY),
        "repair suspension": None,
        "no repairs": SetRepair(Repair.NONE),
        "don't repair the damage": SetRepair(Repair.NONE),
        "don't repair the body": None,
        "repair": None,
        "repair front left": None,
        "fuel eighty": None,
        "energy to percent": None,
        "energy two percent": None,
        "change front left and right": None,
        "what a lovely morning": None,
    },
}


class ParserTest(unittest.TestCase):
    def test_phrases(self):
        for language, phrases in PHRASES.items():
            parser = Parser(load_locale(language))
            for phrase, command in phrases.items():
                with self.subTest(language=language, phrase=phrase):
                    self.assertEqual(parser.parse(phrase), command)

    def test_examples_in_the_window(self):
        kinds = {RefuelToFinish, SetVirtualEnergy, SetFuel, ChangeTyres, KeepTyres}
        kinds.add(SetRepair)
        by_language = []
        for language in PHRASES:
            locale = load_locale(language)
            parser = Parser(locale)
            commands = [parser.parse(example.phrase) for example in locale.examples]
            self.assertEqual({type(command) for command in commands}, kinds)
            by_language.append(commands)
        self.assertEqual(*by_language)

    def test_every_number(self):
        for language, unit in (("ru", "литров"), ("en", "litres")):
            locale = load_locale(language)
            parser = Parser(locale)
            words = {**locale.numbers, **locale.numbers_after_tens}
            for number in range(20, 100):
                tens, ones = number // 10 * 10, number % 10
                phrase = f"{words[tens][0]} {words[ones][0] if ones else ''} {unit}"
                with self.subTest(phrase=phrase):
                    self.assertEqual(parser.parse(phrase), SetFuel(number))


if __name__ == "__main__":
    unittest.main()
