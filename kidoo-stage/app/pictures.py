"""Built-in picture library: safe pictures shown when a topic word comes up (no internet images)."""
import re

PICTURES = {
    "dinosaur": ("🦕", "Dinosaur"), "t-rex": ("🦖", "T. rex"), "dragon": ("🐉", "Dragon"),
    "dog": ("🐶", "Dog"), "cat": ("🐱", "Cat"), "rabbit": ("🐰", "Rabbit"), "horse": ("🐴", "Horse"),
    "kangaroo": ("🦘", "Kangaroo"), "koala": ("🐨", "Koala"), "lion": ("🦁", "Lion"), "tiger": ("🐯", "Tiger"),
    "elephant": ("🐘", "Elephant"), "monkey": ("🐵", "Monkey"), "bear": ("🐻", "Bear"), "panda": ("🐼", "Panda"),
    "penguin": ("🐧", "Penguin"), "shark": ("🦈", "Shark"), "whale": ("🐳", "Whale"), "dolphin": ("🐬", "Dolphin"),
    "fish": ("🐠", "Fish"), "octopus": ("🐙", "Octopus"), "turtle": ("🐢", "Turtle"), "snake": ("🐍", "Snake"),
    "frog": ("🐸", "Frog"), "bird": ("🐦", "Bird"), "owl": ("🦉", "Owl"), "butterfly": ("🦋", "Butterfly"),
    "bee": ("🐝", "Bee"), "spider": ("🕷️", "Spider"), "unicorn": ("🦄", "Unicorn"), "farm": ("🐄", "Farm"),
    "space": ("🚀", "Space"), "rocket": ("🚀", "Rocket"), "moon": ("🌙", "Moon"), "sun": ("☀️", "Sun"),
    "stars": ("⭐", "Stars"), "planet": ("🪐", "Planet"), "earth": ("🌍", "Earth"), "astronaut": ("👩‍🚀", "Astronaut"),
    "rainbow": ("🌈", "Rainbow"), "rain": ("🌧️", "Rain"), "snow": ("❄️", "Snow"), "volcano": ("🌋", "Volcano"),
    "beach": ("🏖️", "Beach"), "tree": ("🌳", "Tree"), "flower": ("🌻", "Flower"), "park": ("🛝", "Playground"),
    "soccer": ("⚽", "Soccer"), "footy": ("🏉", "Footy"), "basketball": ("🏀", "Basketball"), "cricket": ("🏏", "Cricket"),
    "tennis": ("🎾", "Tennis"), "swimming": ("🏊", "Swimming"), "bike": ("🚲", "Bike"), "scooter": ("🛴", "Scooter"),
    "car": ("🚗", "Car"), "truck": ("🚚", "Truck"), "train": ("🚂", "Train"), "plane": ("✈️", "Plane"),
    "boat": ("⛵", "Boat"), "fire truck": ("🚒", "Fire truck"), "police car": ("🚓", "Police car"),
    "robot": ("🤖", "Robot"), "lego": ("🧱", "Blocks"), "game": ("🎮", "Video game"), "puzzle": ("🧩", "Puzzle"),
    "drawing": ("🎨", "Drawing"), "music": ("🎵", "Music"), "guitar": ("🎸", "Guitar"), "piano": ("🎹", "Piano"),
    "dance": ("💃", "Dancing"), "book": ("📚", "Books"), "reading": ("📖", "Reading"), "school": ("🏫", "School"),
    "birthday": ("🎂", "Birthday"), "ice cream": ("🍦", "Ice cream"), "pizza": ("🍕", "Pizza"), "apple": ("🍎", "Apple"),
    "banana": ("🍌", "Banana"), "carrot": ("🥕", "Carrot"), "biscuit": ("🍪", "Biscuit"), "chips": ("🍟", "Chips"),
    "cake": ("🍰", "Cake"), "watermelon": ("🍉", "Watermelon"), "strawberry": ("🍓", "Strawberry"),
    "superhero": ("🦸", "Superhero"), "princess": ("👸", "Princess"), "pirate": ("🏴‍☠️", "Pirate"),
}


_ALIASES = {"dinosaurs": "dinosaur", "dino": "dinosaur", "dinos": "dinosaur", "trex": "t-rex", "t. rex": "t-rex",
            "dogs": "dog", "puppy": "dog", "cats": "cat", "kitten": "cat", "bunny": "rabbit", "fish": "fish",
            "rockets": "rocket", "planets": "planet", "flowers": "flower", "trees": "tree", "playground": "park",
            "slide": "park", "swing": "park", "swings": "park", "monkey bars": "park", "football": "footy",
            "afl": "footy", "biscuits": "biscuit", "cookie": "biscuit", "cookies": "biscuit", "sandwich": "sandwich",
            "books": "book", "cars": "car", "trains": "train", "swim": "swimming", "swam": "swimming", "pool": "swimming",
            "lego": "lego", "blocks": "lego", "drawing": "drawing", "draw": "drawing", "paint": "drawing"}
PICTURES.setdefault("sandwich", ("🥪", "Sandwich"))


def find_picture(*texts: str):
    """Return the key of the first picture whose word appears in the texts (kid's words first)."""
    for text in texts:
        t = " " + re.sub(r"[^a-z. -]", " ", (text or "").lower()) + " "
        for word, key in _ALIASES.items():
            if f" {word} " in t:
                return key
        for key in PICTURES:
            if f" {key} " in t:
                return key
    return None
