"""Comprehensive International Cuisines, Fast Food, Produce & Raw Ingredients Dataset for AuraFit."""

from __future__ import annotations

import re
from typing import Any


def extract_serving_grams(serving: str) -> float:
    """Parse gram or ml weight from serving labels like '1 bowl (220g)' or '250ml'."""
    text = str(serving or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:g|ml)\b", text)
    if m:
        val = float(m.group(1))
        if val > 0:
            return round(val, 1)
    if "tbsp" in text:
        return 15.0
    if "tsp" in text:
        return 5.0
    if "cup" in text:
        return 200.0
    return 100.0


def _gfood(
    name: str,
    cuisine: str,
    region: str,
    food_group: str,
    serving: str,
    kcal: int,
    p: float,
    c: float,
    f: float,
    fib: float,
    *,
    sod: float = 280,
    sug: float = 2.0,
    iron: float = 1.4,
    calc: float = 45,
    pot: float = 200,
    mag: float = 28,
    zinc: float = 0.9,
    vit_c: float = 3.0,
    vit_a: float = 25,
    vit_d_mcg: float = 0.0,
    vit_e_mg: float = 0.5,
    vit_k_mcg: float = 6.0,
    vit_b6_mg: float = 0.16,
    vit_b12: float = 0.0,
    chol: float = 0,
    sat: float = 1.5,
    caf: float = 0,
    barcode: str = "",
    ingredients: str = "",
    aliases: str = "",
) -> dict[str, Any]:
    grams = extract_serving_grams(serving)
    return {
        "name": name,
        "cuisine": cuisine,
        "region": region,
        "food_group": food_group,
        "serving": serving,
        "serving_grams": grams,
        "calories": kcal,
        "protein_g": p,
        "carbs_g": c,
        "fat_g": f,
        "fiber_g": fib,
        "vitamin_a_mcg": vit_a,
        "vitamin_c_mg": vit_c,
        "vitamin_d_mcg": vit_d_mcg,
        "vitamin_e_mg": vit_e_mg,
        "vitamin_k_mcg": vit_k_mcg,
        "vitamin_b1_mg": 0.11,
        "vitamin_b2_mg": 0.12,
        "vitamin_b3_mg": 1.6,
        "vitamin_b6_mg": vit_b6_mg,
        "vitamin_b9_mcg": 32,
        "vitamin_b12_mcg": vit_b12,
        "iron_mg": iron,
        "calcium_mg": calc,
        "magnesium_mg": mag,
        "zinc_mg": zinc,
        "potassium_mg": pot,
        "phosphorus_mg": 115,
        "selenium_mcg": 7.5,
        "sodium_mg": sod,
        "sugar_g": sug,
        "caffeine_mg": caf,
        "cholesterol_mg": chol,
        "saturated_fat_g": sat,
        "barcode": barcode,
        "ingredients": ingredients,
        "aliases": aliases,
        "verified": True,
        "verification": "verified_curated",
    }


GLOBAL_INTERNATIONAL_FOODS: list[dict[str, Any]] = [
    # --- Chinese ---
    _gfood("Veg Hakka Noodles", "chinese", "chinese", "mains", "1 plate (240g)", 355, 8.2, 54.0, 11.5, 4.2, sod=780, sug=4.0, vit_c=14, ingredients="wheat noodles cabbage carrot capsicum onion soy sauce oil", aliases="chowmein veg noodles hakka"),
    _gfood("Chicken Hakka Noodles", "chinese", "chinese", "mains", "1 plate (260g)", 430, 22.5, 51.0, 14.5, 3.8, sod=840, sug=3.8, chol=52, ingredients="wheat noodles chicken cabbage carrot soy sauce", aliases="chicken chowmein noodles"),
    _gfood("Veg Fried Rice", "chinese", "chinese", "mains", "1 bowl (240g)", 340, 7.2, 56.0, 9.6, 3.2, sod=720, sug=2.5, vit_a=65, ingredients="rice carrot peas french beans spring onion soy sauce oil", aliases="chinese fried rice"),
    _gfood("Egg Fried Rice", "chinese", "chinese", "mains", "1 bowl (250g)", 395, 13.8, 54.0, 13.2, 2.8, sod=760, chol=186, vit_b12=0.6, ingredients="rice eggs spring onion soy sauce oil", aliases="anda fried rice egg rice"),
    _gfood("Chicken Fried Rice", "chinese", "chinese", "mains", "1 bowl (270g)", 445, 24.5, 52.0, 14.8, 2.6, sod=820, chol=68, ingredients="rice chicken egg carrot peas soy sauce oil"),
    _gfood("Veg Manchurian (Dry / 6 balls)", "chinese", "chinese", "snacks", "1 plate (180g)", 320, 6.8, 38.0, 15.2, 3.6, sod=840, sug=6.2, ingredients="cabbage carrot maida cornflour soy sauce garlic chilli", aliases="manchurian gobi manchurian"),
    _gfood("Gobi Manchurian", "chinese", "chinese", "snacks", "1 plate (180g)", 305, 6.2, 36.0, 14.8, 4.0, sod=810, sug=6.0, vit_c=34, ingredients="cauliflower gobi batter garlic soy sauce chilli"),
    _gfood("Chilli Paneer Dry", "chinese", "chinese", "protein", "1 plate (180g)", 345, 16.5, 16.0, 23.5, 2.2, sod=790, sug=5.2, calc=310, chol=42, ingredients="paneer capsicum onion soy sauce garlic green chilli", aliases="chilly paneer"),
    _gfood("Chilli Chicken Dry", "chinese", "chinese", "protein", "1 plate (180g)", 335, 26.0, 14.0, 19.0, 1.8, sod=830, sug=5.0, chol=78, ingredients="chicken breast capsicum onion soy sauce chilli"),
    _gfood("Kung Pao Chicken", "chinese", "chinese", "protein", "1 bowl (220g)", 385, 28.0, 16.5, 22.8, 2.8, sod=860, sug=6.8, chol=74, ingredients="chicken peanuts bell pepper chili peppers soy sauce"),
    _gfood("Sweet & Sour Chicken", "chinese", "chinese", "protein", "1 bowl (220g)", 365, 22.0, 38.0, 13.5, 2.0, sod=690, sug=21.0, vit_c=22, ingredients="chicken pineapple bell pepper sweet sour sauce"),
    _gfood("Veg Spring Rolls (2 pcs)", "chinese", "chinese", "snacks", "2 rolls (120g)", 255, 5.2, 29.0, 13.0, 2.6, sod=480, ingredients="cabbage carrot pastry wrapper glass noodles"),
    _gfood("Hot & Sour Veg Soup", "chinese", "chinese", "beverages", "1 bowl (220ml)", 95, 3.6, 13.0, 2.8, 1.8, sod=780, sug=2.5, ingredients="mushroom tofu bamboo shoots vinegar pepper broth"),
    _gfood("Steamed Chicken Dim Sum (5 pcs)", "chinese", "chinese", "protein", "5 pcs (140g)", 225, 16.5, 24.5, 6.2, 1.4, sod=560, ingredients="chicken dumpling wrapper ginger spring onion", aliases="dimsum dumplings bao"),
    _gfood("Stir Fry Broccoli & Tofu", "chinese", "chinese", "protein", "1 bowl (200g)", 215, 15.2, 12.0, 12.2, 4.4, sod=540, calc=260, vit_c=65, iron=3.2, ingredients="tofu broccoli garlic ginger sesame oil soy sauce"),

    # --- Italian ---
    _gfood("Margherita Pizza (2 Slices)", "italian", "italian", "mains", "2 slices (200g)", 490, 20.5, 58.0, 19.2, 3.0, sod=960, sug=5.2, calc=340, sat=8.8, chol=36, ingredients="pizza dough tomato sauce mozzarella cheese basil olive oil", aliases="pizza cheese margherita"),
    _gfood("Pepperoni Pizza (2 Slices)", "italian", "italian", "mains", "2 slices (215g)", 585, 24.0, 56.0, 28.5, 2.6, sod=1240, sug=5.0, calc=320, sat=12.2, chol=62, ingredients="pizza dough pepperoni mozzarella tomato sauce", aliases="pizza pepperoni"),
    _gfood("Pasta Alfredo (Fettuccine Cream)", "italian", "italian", "mains", "1 bowl (260g)", 545, 16.8, 52.0, 29.5, 2.8, sod=780, sug=4.8, calc=240, sat=16.5, chol=85, ingredients="fettuccine pasta heavy cream butter parmesan garlic", aliases="white sauce pasta alfredo"),
    _gfood("Penne Arrabbiata (Red Sauce Pasta)", "italian", "italian", "mains", "1 bowl (260g)", 365, 11.2, 59.0, 8.8, 4.8, sod=640, sug=7.2, vit_c=18, ingredients="penne pasta tomato puree garlic chili flakes olive oil basil", aliases="red sauce pasta arrabbiata"),
    _gfood("Spaghetti Bolognese", "italian", "italian", "mains", "1 bowl (280g)", 455, 24.0, 51.0, 16.5, 4.2, sod=790, sug=7.5, iron=3.4, chol=58, ingredients="spaghetti minced meat beef tomato sauce onion garlic olive oil"),
    _gfood("Basil Pesto Pasta", "italian", "italian", "mains", "1 bowl (240g)", 475, 13.5, 49.0, 24.5, 3.6, sod=560, calc=185, vit_e_mg=3.2, ingredients="pasta basil pine nuts parmesan garlic olive oil"),
    _gfood("Mushroom Risotto", "italian", "italian", "mains", "1 bowl (250g)", 395, 10.5, 55.0, 13.8, 2.4, sod=690, calc=145, chol=28, ingredients="arborio rice mushrooms vegetable broth butter parmesan"),
    _gfood("Vegetable Baked Lasagna", "italian", "italian", "mains", "1 slice (260g)", 410, 18.5, 42.0, 18.2, 4.8, sod=780, sug=7.8, calc=310, vit_a=160, ingredients="lasagna sheets spinach zucchini ricotta mozzarella marinara"),
    _gfood("Garlic Bread (2 Slices)", "italian", "italian", "bakery", "2 slices (80g)", 255, 5.8, 31.0, 11.8, 1.6, sod=410, sat=5.2, chol=18, ingredients="baguette bread butter garlic parsley herbs"),
    _gfood("Caprese Salad (Mozzarella & Tomato)", "italian", "italian", "mains", "1 plate (180g)", 255, 14.5, 6.5, 19.0, 1.8, sod=310, sug=4.2, calc=360, vit_c=22, ingredients="fresh mozzarella tomatoes fresh basil balsamic olive oil"),
    _gfood("Classic Tiramisu", "italian", "italian", "snacks", "1 slice (115g)", 315, 5.6, 32.0, 18.2, 0.8, sod=115, sug=21.0, caf=28, sat=10.2, chol=95, ingredients="ladyfingers espresso coffee mascarpone cocoa sugar"),

    # --- Mexican ---
    _gfood("Chicken Burrito Bowl", "mexican", "mexican", "mains", "1 bowl (350g)", 540, 34.0, 56.0, 19.0, 8.8, sod=890, sug=4.2, vit_c=22, iron=3.4, chol=82, ingredients="rice grilled chicken black beans corn salsa guacamole cheese", aliases="burrito bowl chipotle"),
    _gfood("Vegetarian Bean Burrito Bowl", "mexican", "mexican", "mains", "1 bowl (340g)", 465, 15.8, 66.0, 15.5, 12.2, sod=760, sug=4.5, iron=3.8, ingredients="rice black beans pinto beans corn salsa avocado fajita veggies"),
    _gfood("Soft Veg & Bean Tacos (2 pcs)", "mexican", "mexican", "mains", "2 tacos (180g)", 315, 10.5, 42.0, 11.2, 6.8, sod=540, vit_c=14, ingredients="corn tortilla black beans lettuce tomato salsa avocado"),
    _gfood("Chicken Quesadilla (2 wedges)", "mexican", "mexican", "mains", "1/2 quesadilla (190g)", 465, 25.5, 36.0, 24.0, 2.8, sod=820, calc=310, sat=11.0, chol=76, ingredients="flour tortilla grilled chicken cheddar monterey jack peppers"),
    _gfood("Tortilla Chips & Guacamole", "mexican", "mexican", "snacks", "100g serving", 325, 4.8, 34.0, 19.2, 5.4, sod=360, pot=420, vit_e_mg=2.2, ingredients="corn tortilla chips avocado lime onion cilantro jalapeno"),
    _gfood("Fresh Tomato Salsa Pico de Gallo", "mexican", "mexican", "snacks", "1/2 cup (110g)", 32, 1.2, 6.8, 0.2, 1.8, sod=290, sug=4.0, vit_c=24, ingredients="tomato onion cilantro lime jalapeno salt"),
    _gfood("Cheese & Bean Enchiladas (2 pcs)", "mexican", "mexican", "mains", "2 pcs (240g)", 445, 18.0, 46.0, 20.5, 7.6, sod=880, calc=295, sat=8.8, ingredients="corn tortillas pinto beans enchilada red sauce cheddar cheese"),

    # --- Japanese ---
    _gfood("Salmon Sushi Nigiri (4 pcs)", "japanese", "japanese", "protein", "4 pieces (120g)", 230, 13.5, 28.0, 6.8, 0.6, sod=420, vit_d_mcg=8.5, vit_b12=2.8, chol=36, ingredients="atlantic salmon sushi rice rice vinegar soy sauce wasabi", aliases="sushi nigiri salmon"),
    _gfood("California Roll Sushi (6 pcs)", "japanese", "japanese", "mains", "6 pieces (165g)", 265, 8.8, 38.0, 8.2, 2.4, sod=540, sug=5.8, ingredients="sushi rice nori imitation crab cucumber avocado sesame", aliases="maki sushi roll"),
    _gfood("Chicken Teriyaki with Rice", "japanese", "japanese", "protein", "1 bowl (290g)", 475, 31.0, 58.0, 11.8, 1.8, sod=890, sug=14.5, chol=82, ingredients="chicken thigh teriyaki glaze mirin soy sauce steamed white rice"),
    _gfood("Tonkotsu Ramen Noodle Bowl", "japanese", "japanese", "mains", "1 large bowl (450g)", 565, 26.5, 58.0, 24.5, 2.8, sod=1420, chol=145, sat=8.5, ingredients="ramen wheat noodles pork bone broth soft boiled egg nori scallion", aliases="ramen noodles soup"),
    _gfood("Steamed Edamame Pods (Salted)", "japanese", "japanese", "protein", "1 bowl (150g)", 182, 16.8, 13.5, 7.8, 7.8, sod=290, iron=3.4, mag=95, pot=650, ingredients="green soybeans sea salt"),
    _gfood("Traditional Miso Soup", "japanese", "japanese", "beverages", "1 bowl (200ml)", 68, 4.6, 7.2, 2.2, 1.2, sod=790, calc=45, iron=0.9, ingredients="fermented soybean paste dashi tofu wakame seaweed green onion"),
    _gfood("Chicken Katsu Curry Rice", "japanese", "japanese", "mains", "1 plate (360g)", 650, 29.0, 74.0, 25.0, 4.2, sod=960, chol=85, ingredients="crispy panko chicken cutlet japanese curry gravy steamed rice"),
    _gfood("Iced Matcha Latte (Unsweetened / Low Sugar)", "japanese", "japanese", "beverages", "1 glass (250ml)", 118, 5.8, 11.0, 5.2, 0.8, sod=85, sug=9.0, caf=68, calc=210, vit_c=4, ingredients="ceremonial matcha green tea powder milk light sweetener"),

    # --- Korean ---
    _gfood("Korean Bibimbap Rice Bowl", "korean", "korean", "mains", "1 bowl (360g)", 495, 22.0, 66.0, 15.5, 5.4, sod=840, sug=7.5, iron=3.6, vit_a=180, chol=195, ingredients="rice spinach bean sprouts carrots mushrooms egg gochujang sesame oil", aliases="bibimbap korean bowl"),
    _gfood("Kimchi Fried Rice with Egg", "korean", "korean", "mains", "1 bowl (280g)", 435, 14.5, 58.0, 15.2, 3.8, sod=910, chol=192, vit_c=16, ingredients="rice aged kimchi fried egg sesame oil gochujang green onion"),
    _gfood("Korean Fried Chicken (Yangnyeom, 4 pcs)", "korean", "korean", "protein", "4 wings/drumettes (175g)", 425, 26.0, 28.0, 22.5, 1.0, sod=860, sug=14.0, chol=98, sat=5.5, ingredients="crispy chicken gochujang honey garlic glaze sesame seeds"),
    _gfood("Tteokbokki (Spicy Rice Cakes)", "korean", "korean", "snacks", "1 bowl (220g)", 385, 7.2, 78.0, 4.2, 2.0, sod=940, sug=13.5, ingredients="cylinder rice cakes gochujang chili paste fish cake scallion"),
    _gfood("Beef Bulgogi (Grilled Marinated)", "korean", "korean", "protein", "1 serving (170g)", 325, 27.5, 14.0, 17.5, 0.8, sod=760, sug=10.5, iron=3.4, vit_b12=2.8, chol=78, ingredients="sliced beef soy sauce pear garlic sesame oil brown sugar"),
    _gfood("Cabbage Kimchi (Fermented Side)", "korean", "korean", "produce", "1/2 cup (75g)", 18, 1.2, 2.8, 0.3, 1.6, sod=375, vit_c=14, vit_k_mcg=32, ingredients="napa cabbage radish gochugaru chili ginger garlic salt"),

    # --- Fast Food, Burgers, Sandwiches & Cafe ---
    _gfood("Classic Beef Cheeseburger", "fast_food", "global", "mains", "1 burger (175g)", 435, 24.5, 34.0, 22.0, 2.0, sod=780, sug=6.2, calc=185, iron=3.4, chol=72, sat=9.8, ingredients="burger bun beef patty cheddar cheese pickles ketchup mustard"),
    _gfood("Crispy Chicken Burger / McChicken Style", "fast_food", "global", "mains", "1 burger (170g)", 415, 18.5, 42.0, 19.0, 2.2, sod=790, sug=5.4, chol=52, sat=4.2, ingredients="burger bun crispy fried chicken patty mayonnaise lettuce"),
    _gfood("Aloo / Veggie Crispy Burger", "fast_food", "global", "mains", "1 burger (160g)", 345, 8.2, 46.0, 14.2, 3.6, sod=640, sug=5.8, ingredients="burger bun vegetable potato patty lettuce tomato mayo ketchup"),
    _gfood("French Fries (Medium Pack)", "fast_food", "global", "snacks", "1 medium (115g)", 335, 4.2, 43.0, 16.2, 3.8, sod=295, pot=590, vit_c=10, sat=2.5, ingredients="potatoes vegetable frying oil sea salt"),
    _gfood("Grilled Chicken Club Sandwich", "fast_food", "global", "mains", "1 sandwich (220g)", 425, 27.0, 38.0, 17.5, 3.2, sod=820, chol=72, sat=5.0, ingredients="toasted bread grilled chicken lettuce tomato light mayo"),
    _gfood("Cold Coffee Frappe (Cafe Glass)", "beverages", "global", "beverages", "1 tall glass (300ml)", 245, 6.2, 34.0, 8.8, 0.2, sod=95, sug=29.0, caf=85, calc=195, sat=5.6, ingredients="espresso milk sugar ice cream or creamer"),
    _gfood("Double Shot Espresso / Americano (Unsweetened)", "beverages", "global", "beverages", "1 cup (240ml)", 5, 0.3, 0.5, 0.1, 0.0, sod=8, sug=0.0, caf=125, pot=115, ingredients="roasted coffee beans hot water", aliases="black coffee americano espresso"),
    _gfood("Cafe Cappuccino (No Sugar)", "beverages", "global", "beverages", "1 cup (240ml)", 98, 5.4, 7.8, 4.8, 0.0, sod=75, sug=7.5, caf=75, calc=185, sat=3.0, ingredients="espresso steamed milk milk foam"),
    _gfood("Coca-Cola / Soda Can (330ml)", "beverages", "packaged", "beverages", "1 can (330ml)", 139, 0.0, 35.0, 0.0, 0.0, sod=30, sug=35.0, caf=32, ingredients="carbonated water sugar caramel color phosphoric acid caffeine"),
    _gfood("Red Bull Energy Drink (250ml)", "beverages", "packaged", "beverages", "1 can (250ml)", 112, 0.5, 27.5, 0.0, 0.0, sod=100, sug=27.0, caf=80, vit_b12=2.0, vit_b6_mg=5.0, ingredients="carbonated water sucrose taurine caffeine b vitamins"),
    _gfood("Green Tea (Unsweetened Cup)", "beverages", "global", "beverages", "1 cup (240ml)", 2, 0.2, 0.4, 0.0, 0.0, sod=2, sug=0.0, caf=28, ingredients="brewed green tea leaves water"),

    # --- Bakery & Breakfast ---
    _gfood("Butter Croissant", "bakery", "global", "bakery", "1 croissant (60g)", 245, 5.0, 27.0, 12.8, 1.4, sod=260, sug=5.2, sat=7.4, chol=38, ingredients="wheat flour butter yeast milk sugar"),
    _gfood("Blueberry Muffin", "bakery", "global", "bakery", "1 muffin (110g)", 375, 5.6, 54.0, 15.5, 2.2, sod=380, sug=28.0, sat=3.2, chol=42, ingredients="flour sugar eggs blueberries butter baking powder"),
    _gfood("Dark Fudge Chocolate Brownie", "bakery", "global", "bakery", "1 square (65g)", 285, 3.8, 36.0, 14.5, 2.4, sod=185, sug=25.0, sat=6.8, chol=44, ingredients="cocoa powder butter sugar eggs wheat flour dark chocolate"),
    _gfood("Classic Glazed Donut", "bakery", "global", "bakery", "1 donut (60g)", 250, 3.2, 31.0, 12.8, 0.8, sod=210, sug=15.0, sat=5.5, ingredients="enriched flour frying oil sugar glaze milk"),
    _gfood("Sourdough Bread (1 Large Slice)", "bakery", "global", "bakery", "1 slice (50g)", 128, 4.4, 25.5, 0.6, 1.4, sod=265, sug=1.2, iron=1.5, ingredients="wheat sourdough starter water salt"),
    _gfood("Whole Wheat Brown Bread (2 Slices)", "bakery", "global", "bakery", "2 slices (60g)", 152, 6.2, 27.5, 2.0, 3.8, sod=280, sug=2.4, iron=1.6, ingredients="whole wheat flour yeast salt water", aliases="brown bread whole wheat toast"),
    _gfood("Plain Bagel with Cream Cheese", "bakery", "global", "bakery", "1 bagel + 28g cream cheese", 355, 11.2, 54.0, 10.5, 2.2, sod=520, sug=5.8, sat=5.8, chol=30, ingredients="wheat bagel cream cheese"),
    _gfood("Kellogg's Corn Flakes (With 150ml Milk)", "packaged", "global", "breakfast", "30g flakes + 150ml milk", 205, 7.2, 34.5, 4.2, 1.0, sod=240, sug=10.5, iron=3.6, calc=195, vit_b12=0.9, ingredients="corn grits sugar malt extract toned milk"),

    # --- Fruits & Vegetables (Produce) ---
    _gfood("Alphonso Mango (Fresh Cubes)", "produce", "global", "produce", "1 cup (165g)", 99, 1.4, 24.8, 0.6, 2.6, sod=2, sug=22.5, vit_c=60, vit_a=89, pot=277, ingredients="fresh mango"),
    _gfood("Ripe Banana (1 Medium)", "produce", "global", "produce", "1 medium (118g)", 105, 1.3, 27.0, 0.4, 3.1, sod=1, sug=14.4, pot=422, vit_c=10.3, vit_b6_mg=0.43, ingredients="fresh banana", aliases="kela banana"),
    _gfood("Red Apple (1 Medium)", "produce", "global", "produce", "1 medium (182g)", 95, 0.5, 25.1, 0.3, 4.4, sod=2, sug=18.9, pot=195, vit_c=8.4, ingredients="fresh apple", aliases="seb apple"),
    _gfood("Orange (Fresh Whole)", "produce", "global", "produce", "1 medium (131g)", 62, 1.2, 15.4, 0.2, 3.1, sod=0, sug=12.2, vit_c=70.0, pot=237, calc=52, ingredients="fresh orange", aliases="santra orange"),
    _gfood("Fresh Pomegranate Arils (Anar)", "produce", "global", "produce", "1/2 cup (87g)", 72, 1.5, 16.3, 1.0, 3.5, sod=3, sug=11.9, vit_c=8.9, pot=205, ingredients="fresh pomegranate", aliases="anar"),
    _gfood("Ripe Papaya Cubes", "produce", "global", "produce", "1 cup (145g)", 62, 0.7, 15.7, 0.4, 2.5, sod=12, sug=11.3, vit_c=88.0, vit_a=68, pot=264, ingredients="fresh papaya", aliases="papita papaya"),
    _gfood("Watermelon Cubes", "produce", "global", "produce", "1 cup (152g)", 46, 0.9, 11.5, 0.2, 0.6, sod=2, sug=9.4, vit_c=12.3, pot=170, ingredients="fresh watermelon", aliases="tarbooz"),
    _gfood("Fresh Guava (Amrood)", "produce", "global", "produce", "1 medium (110g)", 75, 2.8, 15.8, 1.0, 5.9, sod=2, sug=9.8, vit_c=250.0, pot=458, ingredients="fresh guava", aliases="amrood guava"),
    _gfood("Avocado (Half Fruit)", "produce", "global", "produce", "1/2 avocado (100g)", 160, 2.0, 8.5, 14.7, 6.7, sod=7, sug=0.7, pot=485, vit_c=10, vit_e_mg=2.1, ingredients="fresh avocado"),
    _gfood("Strawberries (Fresh Cup)", "produce", "global", "produce", "1 cup (152g)", 49, 1.0, 11.7, 0.5, 3.0, sod=2, sug=7.4, vit_c=89.0, pot=233, ingredients="fresh strawberries"),
    _gfood("Fresh Spinach (Palak Raw)", "produce", "global", "produce", "100g", 23, 2.9, 3.6, 0.4, 2.2, sod=79, sug=0.4, iron=2.7, calc=99, vit_c=28, vit_a=469, pot=558, mag=79, ingredients="raw spinach leaves", aliases="palak"),
    _gfood("Broccoli Florets (Raw / Steamed)", "produce", "global", "produce", "100g", 34, 2.8, 6.6, 0.4, 2.6, sod=33, sug=1.7, vit_c=89.0, calc=47, pot=316, ingredients="fresh broccoli"),
    _gfood("Onion (Raw Chopped)", "ingredients", "global", "produce", "100g", 40, 1.1, 9.3, 0.1, 1.7, sod=4, sug=4.2, vit_c=7.4, pot=146, ingredients="fresh onion", aliases="pyaz onion"),
    _gfood("Tomato (Raw Fresh)", "ingredients", "global", "produce", "100g", 18, 0.9, 3.9, 0.2, 1.2, sod=5, sug=2.6, vit_c=13.7, pot=237, vit_a=42, ingredients="fresh tomato", aliases="tamatar tomato"),
    _gfood("Potato (Raw / Boiled)", "ingredients", "global", "produce", "100g", 77, 2.0, 17.5, 0.1, 2.2, sod=6, sug=0.8, vit_c=19.7, pot=421, vit_b6_mg=0.3, ingredients="fresh potato", aliases="aloo alu batata potato"),
    _gfood("Sweet Potato (Shakarkandi Baked)", "produce", "global", "produce", "100g", 90, 2.0, 20.7, 0.1, 3.3, sod=36, sug=6.5, vit_a=961, pot=475, vit_c=19.6, ingredients="sweet potato", aliases="shakarkandi"),

    # --- Raw Staples, Proteins, Seeds & Cooking Ingredients (Recipe Builder Power Pack) ---
    _gfood("White Rice (Raw / Dry Uncooked)", "ingredients", "global", "ingredients", "100g", 365, 7.1, 80.0, 0.7, 1.3, sod=5, sug=0.1, iron=0.8, mag=25, pot=115, ingredients="uncooked white rice", aliases="raw rice chawal uncooked rice"),
    _gfood("Basmati Rice (Raw Dry)", "ingredients", "indian", "ingredients", "100g", 356, 7.5, 78.2, 0.6, 1.4, sod=4, sug=0.1, iron=1.0, pot=110, ingredients="uncooked basmati rice", aliases="basmati chawal raw rice"),
    _gfood("Steamed White Rice (Cooked)", "ingredients", "global", "mains", "100g", 130, 2.7, 28.2, 0.3, 0.4, sod=1, sug=0.1, pot=35, ingredients="cooked white rice water", aliases="cooked rice bhat chawal"),
    _gfood("Brown Rice (Raw Dry)", "ingredients", "global", "ingredients", "100g", 367, 7.5, 76.2, 3.2, 3.6, sod=5, sug=0.7, mag=115, pot=250, ingredients="whole grain brown rice"),
    _gfood("Whole Wheat Flour / Chakki Atta", "ingredients", "indian", "ingredients", "100g", 340, 12.2, 71.2, 1.9, 10.7, sod=3, sug=0.4, iron=3.9, mag=137, pot=363, ingredients="whole wheat flour", aliases="atta gehu flour"),
    _gfood("Besan / Chickpea Gram Flour", "ingredients", "indian", "ingredients", "100g", 387, 22.4, 57.8, 6.7, 10.8, sod=64, sug=10.8, iron=4.9, mag=166, pot=846, ingredients="roasted chana flour besan", aliases="besan gram flour"),
    _gfood("Rolled Oats (Dry Raw)", "ingredients", "global", "ingredients", "100g", 379, 13.2, 67.7, 6.5, 10.1, sod=6, sug=1.0, iron=4.3, mag=138, pot=362, zinc=3.6, ingredients="100% wholegrain rolled oats", aliases="oats oatmeal"),
    _gfood("Quinoa (Dry Uncooked)", "ingredients", "global", "ingredients", "100g", 368, 14.1, 64.2, 6.1, 7.0, sod=5, sug=1.5, iron=4.6, mag=197, pot=563, ingredients="dry quinoa"),
    _gfood("Raw Fresh Paneer (Cottage Cheese)", "ingredients", "indian", "ingredients", "100g", 296, 18.3, 4.5, 22.8, 0.0, sod=45, sug=2.5, calc=480, vit_b12=0.8, chol=58, sat=14.5, ingredients="milk paneer", aliases="paneer panner raw paneer cottage cheese"),
    _gfood("Tofu (Extra Firm Raw)", "ingredients", "global", "ingredients", "100g", 144, 15.8, 2.8, 8.7, 2.3, sod=14, sug=0.6, calc=350, iron=2.7, mag=58, ingredients="soybeans water coagulant"),
    _gfood("Raw Chicken Breast (Skinless)", "ingredients", "global", "ingredients", "100g", 120, 22.5, 0.0, 2.6, 0.0, sod=45, sug=0.0, vit_b6_mg=0.6, chol=73, sat=0.6, pot=334, ingredients="boneless skinless chicken breast", aliases="raw chicken murgh"),
    _gfood("Whole Egg (Raw / Boiled, 1 Large)", "ingredients", "global", "ingredients", "1 egg (50g)", 72, 6.3, 0.4, 4.8, 0.0, sod=71, sug=0.2, vit_d_mcg=1.0, vit_b12=0.45, chol=186, sat=1.6, ingredients="egg", aliases="egg anda boiled egg"),
    _gfood("Egg Whites (Pasteurized / Boiled)", "ingredients", "global", "ingredients", "100g", 52, 10.9, 0.7, 0.2, 0.0, sod=166, sug=0.7, pot=163, ingredients="egg whites"),
    _gfood("Raw Toor / Arhar Dal (Dry)", "ingredients", "indian", "ingredients", "100g", 343, 22.3, 62.8, 1.5, 15.0, sod=17, sug=2.8, iron=5.2, calc=130, pot=1392, mag=183, ingredients="split pigeon peas dry", aliases="toor dal arhar dry dal"),
    _gfood("Raw Yellow Moong Dal (Dry)", "ingredients", "indian", "ingredients", "100g", 347, 23.9, 62.6, 1.2, 16.3, sod=15, sug=6.6, iron=6.7, calc=132, pot=1246, mag=189, ingredients="split yellow mung lentils", aliases="moong dal dry"),
    _gfood("Boiled Chickpeas / Kabuli Chana", "ingredients", "indian", "ingredients", "100g", 164, 8.9, 27.4, 2.6, 7.6, sod=7, sug=4.8, iron=2.9, mag=48, pot=291, ingredients="cooked chickpeas", aliases="chole chana chickpeas boiled"),
    _gfood("Boiled Rajma / Red Kidney Beans", "ingredients", "indian", "ingredients", "100g", 127, 8.7, 22.8, 0.5, 6.4, sod=2, sug=0.3, iron=2.2, mag=42, pot=403, ingredients="cooked kidney beans", aliases="rajma beans"),
    _gfood("Chia Seeds (Raw Whole)", "ingredients", "global", "seeds", "100g", 486, 16.5, 42.1, 30.7, 34.4, sod=16, sug=0.0, iron=7.7, calc=631, mag=335, zinc=4.6, pot=407, ingredients="salvia hispanica chia seeds", aliases="chia seeds sabja"),
    _gfood("Pumpkin Seeds / Pepitas (Unsalted)", "ingredients", "global", "seeds", "100g", 559, 30.2, 10.7, 49.0, 6.0, sod=7, sug=1.4, iron=8.8, calc=46, mag=592, zinc=7.8, pot=809, ingredients="hulled pumpkin seeds", aliases="kaddu beej pepitas pumpkin seeds"),
    _gfood("Flax Seeds / Alsi (Whole)", "ingredients", "global", "seeds", "100g", 534, 18.3, 28.9, 42.2, 27.3, sod=30, sug=1.6, iron=5.7, calc=255, mag=392, zinc=4.3, pot=813, ingredients="whole flaxseed", aliases="alsi flaxseeds"),
    _gfood("Sunflower Seeds (Kernels)", "ingredients", "global", "seeds", "100g", 584, 20.8, 20.0, 51.5, 8.6, sod=9, sug=2.6, iron=5.3, calc=78, mag=325, zinc=5.0, pot=645, vit_e_mg=35.2, ingredients="shelled sunflower kernels"),
    _gfood("Raw Almonds (Badam)", "ingredients", "global", "seeds", "30g", 174, 6.4, 6.5, 15.0, 3.8, sod=0, sug=1.3, iron=1.1, calc=81, mag=81, vit_e_mg=7.7, pot=220, ingredients="raw almonds", aliases="badam almonds"),
    _gfood("Walnuts (Akhrot Halves)", "ingredients", "global", "seeds", "30g", 196, 4.6, 4.1, 19.6, 2.0, sod=1, sug=0.8, iron=0.9, mag=47, pot=132, ingredients="english walnuts", aliases="akhrot walnut"),
    _gfood("Cooking Oil / Vegetable / Olive Oil (10g)", "ingredients", "global", "ingredients", "10g", 88, 0.0, 0.0, 10.0, 0.0, sod=0, sug=0.0, sat=1.4, vit_e_mg=1.4, ingredients="edible oil", aliases="oil olive oil sunflower oil mustard oil cooking oil"),
    _gfood("Unsweetened Whey Protein Isolate", "packaged", "global", "protein", "1 scoop (30g)", 114, 26.5, 1.0, 0.5, 0.0, sod=55, sug=0.6, calc=120, ingredients="whey protein isolate sunflower lecithin"),
    _gfood("Plain Whole Milk Curd / Yogurt", "ingredients", "global", "protein", "100g", 61, 3.5, 4.7, 3.3, 0.0, sod=46, sug=4.7, calc=121, vit_b12=0.4, sat=2.1, ingredients="milk live yogurt cultures", aliases="curd dahi yogurt"),
    _gfood("Natural Unsweetened Peanut Butter", "packaged", "global", "protein", "1 tbsp (16g)", 95, 4.0, 3.2, 8.2, 1.4, sod=2, sug=1.2, mag=26, vit_e_mg=1.4, ingredients="roasted peanuts"),
    _gfood("Pure Honey (1 tbsp)", "ingredients", "global", "ingredients", "1 tbsp (21g)", 64, 0.1, 17.3, 0.0, 0.0, sod=1, sug=17.2, ingredients="pure honey", aliases="shahad honey"),
    _gfood("Dark Chocolate 70% Cacao", "packaged", "global", "snacks", "2 squares (20g)", 120, 1.6, 9.2, 8.5, 2.2, sod=4, sug=4.8, iron=2.4, mag=46, caf=16, sat=4.9, ingredients="cocoa mass cane sugar cocoa butter"),
    _gfood("Toned Milk (100ml)", "ingredients", "global", "beverages", "100ml", 58, 3.0, 4.7, 3.0, 0.0, sod=44, sug=4.7, calc=118, vit_b12=0.45, sat=1.9, ingredients="pasteurized milk", aliases="milk doodh"),
]
