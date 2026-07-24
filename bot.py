import os
import asyncio
import logging
import django
from decimal import Decimal
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardRemove
from asgiref.sync import sync_to_async

# ================= DJANGO БАПТАУЛАРЫ =================
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from dispatcher.models import User, DriverProfile, Order

# ================= БОТ БАПТАУЛАРЫ =================
TOKEN = "8725346289:AAHD3xYjGBZovh2yv0RAIl1VEe98PZJBLgM"
ORDERS_CHAT_ID = "@gazel_zakazdar_kz"

bot = Bot(token=TOKEN)
dp = Dispatcher()

# ================= FSM КҮЙЛЕРІ =================
class DriverRegistration(StatesGroup):
    phone = State()
    car_model = State()
    car_number = State()

class CityOrderState(StatesGroup):
    city = State()
    pickup = State()
    dropoff = State()
    cargo = State()
    price = State()
    phone = State()

class IntercityOrderState(StatesGroup):
    departure = State()
    destination = State()
    cargo = State()
    price = State()
    phone = State()

# ================= БАЗАМЕН ЖҰМЫС ФУНКЦИЯЛАРЫ =================
@sync_to_async
def save_or_update_client(telegram_id, full_name, phone):
    user, _ = User.objects.update_or_create(
        telegram_id=telegram_id,
        defaults={'full_name': full_name or "Аты жоқ", 'phone': phone, 'role': User.Role.CLIENT}
    )
    return user

@sync_to_async
def check_driver_registered(telegram_id):
    return DriverProfile.objects.filter(user__telegram_id=telegram_id).exists()

@sync_to_async
def complete_driver_registration(telegram_id, phone, car_model, car_number):
    user, _ = User.objects.update_or_create(
        telegram_id=telegram_id,
        defaults={'phone': phone, 'role': User.Role.DRIVER}
    )
    driver, _ = DriverProfile.objects.get_or_create(user=user)
    driver.car_model = car_model
    driver.car_number = car_number
    driver.status = DriverProfile.Status.ONLINE
    driver.save()
    return driver

@sync_to_async
def create_city_order(client_tg_id, city, pickup, dropoff, cargo, price):
    client = User.objects.get(telegram_id=client_tg_id)
    return Order.objects.create(
        client=client, order_type=Order.OrderType.CITY, city=city,
        pickup_address=pickup, dropoff_address=dropoff,
        cargo_description=cargo, price=Decimal(price)
    )

@sync_to_async
def create_intercity_order(client_tg_id, dep, dest, cargo, price):
    client = User.objects.get(telegram_id=client_tg_id)
    return Order.objects.create(
        client=client, order_type=Order.OrderType.INTERCITY,
        departure_city=dep, destination_city=dest,
        cargo_description=cargo, price=Decimal(price)
    )

@sync_to_async
def process_order_acceptance(order_id, driver_tg_id):
    try:
        order = Order.objects.select_related('client', 'driver__user').get(id=order_id)
        if order.status != Order.OrderStatus.SEARCHING:
            return False, "Бұл тапсырысты басқа жүргізуші алып қойды!", None

        driver = DriverProfile.objects.get(user__telegram_id=driver_tg_id)
        order.driver = driver
        order.status = Order.OrderStatus.ACCEPTED
        order.save()

        data = {
            'order_id': order.id,
            'client_name': order.client.full_name,
            'client_phone': order.client.phone,
            'client_tg_id': order.client.telegram_id,
            'driver_name': driver.user.full_name,
            'car_model': driver.car_model,
            'car_number': driver.car_number,
            'driver_tg_id': driver.user.telegram_id
        }
        return True, "Сәтті!", data
    except Exception as e:
        return False, str(e), None

@sync_to_async
def cancel_driver_order(order_id, driver_tg_id):
    try:
        order = Order.objects.select_related('driver__user').get(id=order_id)
        if order.driver and order.driver.user.telegram_id == driver_tg_id:
            order.driver = None
            order.status = Order.OrderStatus.SEARCHING
            order.save()
            return True
        return False
    except Exception:
        return False

# ================= 1. БАСТЫ МӘЗІР =================
@dp.message(Command("start"))
async def start_handler(message: types.Message, state: FSMContext):
    await state.clear()
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Қала ішіне көлік алу")],
            [KeyboardButton(text="🌍 Қалааралық жүк тасу")]
        ],
        resize_keyboard=True
    )
    await message.answer(
        "👋 **Умный Диспетчер** жүйесіне қош келдіңіз!\n\n"
        "Қызмет түрін таңдаңыз 👇\n\n"
        "*(Жүргізушілер үшін тіркелу: /driver)*",
        reply_markup=kb, parse_mode="Markdown"
    )

# ================= 2. ҚАЛА ІШІ ТАПСЫРЫС =================
@dp.message(F.text == "📍 Қала ішіне көлік алу")
async def city_start(message: types.Message, state: FSMContext):
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Шымкент")], [KeyboardButton(text="Алматы")]],
        resize_keyboard=True
    )
    await state.set_state(CityOrderState.city)
    await message.answer("🏢 Қай қаладасыз?", reply_markup=kb)

@dp.message(CityOrderState.city)
async def city_pickup(message: types.Message, state: FSMContext):
    if message.text not in ["Шымкент", "Алматы"]:
        await message.answer("Түймелердің бірін таңдаңыз!")
        return
    city_val = "shymkent" if message.text == "Шымкент" else "almaty"
    await state.update_data(city=city_val, city_name=message.text)
    await state.set_state(CityOrderState.pickup)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Қазіргі тұрған жерімді жіберу", request_location=True)],
            [KeyboardButton(text="✍️ Мекенжайды қолмен жазу")]
        ],
        resize_keyboard=True
    )
    await message.answer("📍 Жүкті **ҚАЙДАН** аламыз?\nТөмендегі батырманы басып локацияңызды жіберіңіз:", reply_markup=kb)

@dp.message(CityOrderState.pickup, F.location)
async def city_dropoff_location(message: types.Message, state: FSMContext):
    lat = message.location.latitude
    lon = message.location.longitude
    
    # Карта сілтемелерін жасаймыз
    yandex_link = f"https://yandex.ru/maps/?pt={lon},{lat}&z=16&l=map"
    gis_link = f"https://2gis.kz/geo/{lon},{lat}"
    
    pickup_address = f"📍 [Yandex-тен ашу]({yandex_link}) | [2GIS-тен ашу]({gis_link})"
    
    await state.update_data(pickup=pickup_address)
    await state.set_state(CityOrderState.dropoff)
    await message.answer("🎯 Жүкті **ҚАЙДА** апарамыз? (Баратын мекенжайды жазыңыз)", reply_markup=ReplyKeyboardRemove())

@dp.message(CityOrderState.pickup, F.text)
async def city_dropoff_text(message: types.Message, state: FSMContext):
    if message.text == "✍️ Мекенжайды қолмен жазу":
        await message.answer("Қайдан алатынымызды мәтінмен жазып жіберіңіз:", reply_markup=ReplyKeyboardRemove())
        return

    # Егер мәтінмен жазса, 2gis пен yandex-ке іздеу сілтемесін қосамыз
    text_val = message.text
    yandex_search = f"https://yandex.ru/maps/?text={text_val.replace(' ', '+')}"
    gis_search = f"https://2gis.kz/search/{text_val.replace(' ', '+')}"
    
    pickup_address = f"📍 {text_val} \n([Yandex]({yandex_search}) | [2GIS]({gis_search}))"

    await state.update_data(pickup=pickup_address)
    await state.set_state(CityOrderState.dropoff)
    await message.answer("🎯 Жүкті **ҚАЙДА** апарамыз? (Баратын мекенжайды жазыңыз)", reply_markup=ReplyKeyboardRemove())

@dp.message(CityOrderState.dropoff)
async def city_cargo(message: types.Message, state: FSMContext):
    await state.update_data(dropoff=message.text)
    await state.set_state(CityOrderState.cargo)
    await message.answer("📦 Жүктің сипаттамасы қандай? (Мысалы: 2 диван, 5 қап)")

@dp.message(CityOrderState.cargo)
async def city_price(message: types.Message, state: FSMContext):
    await state.update_data(cargo=message.text)
    await state.set_state(CityOrderState.price)
    await message.answer("💵 Қанша төлейсіз? Бағаңызды жазыңыз (Тек сан, мысалы: 4000):")

@dp.message(CityOrderState.price)
async def city_phone_ask(message: types.Message, state: FSMContext):
    await state.update_data(price=message.text)
    await state.set_state(CityOrderState.phone)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Телефон нөмірін бөлісу", request_contact=True)]],
        resize_keyboard=True
    )
    await message.answer("📞 Жүргізуші сізбен байланысу үшін **телефон нөміріңізді** жіберіңіз:", reply_markup=kb)

@dp.message(CityOrderState.phone, F.contact)
async def city_finish(message: types.Message, state: FSMContext):
    phone_number = message.contact.phone_number
    await save_or_update_client(message.from_user.id, message.from_user.full_name, phone_number)
    
    data = await state.get_data()
    await state.clear()
    
    order = await create_city_order(
        message.from_user.id, data['city'], data['pickup'],
        data['dropoff'], data['cargo'], data['price']
    )
    
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Қала ішіне көлік алу")],
            [KeyboardButton(text="🌍 Қалааралық жүк тасу")]
        ],
        resize_keyboard=True
    )
    
    await message.answer(f"✅ **Тапсырыс қабылданды! (#{order.id})**\nЖүргізушілер чатына жіберілді. Көлік табылғанда сізге хабарлама келеді.", reply_markup=kb, parse_mode="Markdown")
    
    text = (
        f"🚨 **[{data['city_name'].upper()}] | Қала іші | Заказ #{order.id}**\n\n"
        f"📍 Қайдан: {data['pickup']}\n"
        f"🎯 Қайда: **{data['dropoff']}**\n"
        f"📦 Жүк: {data['cargo']}\n"
        f"💵 Бағасы: **{data['price']} ₸**\n"
    )
    inline_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Заказды қабылдау", callback_data=f"accept_{order.id}")]])
    await bot.send_message(chat_id=ORDERS_CHAT_ID, text=text, reply_markup=inline_kb, parse_mode="Markdown", disable_web_page_preview=True)

# ================= 3. ҚАЛААРАЛЫҚ ТАПСЫРЫС =================
@dp.message(F.text == "🌍 Қалааралық жүк тасу")
async def intercity_start(message: types.Message, state: FSMContext):
    await state.set_state(IntercityOrderState.departure)
    await message.answer("📦 Қай қаладан шығасыз? (Мысалы: Шымкент)", reply_markup=ReplyKeyboardRemove())

@dp.message(IntercityOrderState.departure)
async def intercity_dep(message: types.Message, state: FSMContext):
    await state.update_data(departure=message.text)
    await state.set_state(IntercityOrderState.destination)
    await message.answer("🎯 Қай қалаға барасыз? (Мысалы: Астана)")

@dp.message(IntercityOrderState.destination)
async def intercity_dest(message: types.Message, state: FSMContext):
    await state.update_data(destination=message.text)
    await state.set_state(IntercityOrderState.cargo)
    await message.answer("📝 Жүктің сипаттамасын жазыңыз (Мысалы: Үй заттары көшуге):")

@dp.message(IntercityOrderState.cargo)
async def intercity_cargo(message: types.Message, state: FSMContext):
    await state.update_data(cargo=message.text)
    await state.set_state(IntercityOrderState.price)
    await message.answer("💵 Ұсынатын бағаңыз? (Мысалы: 70000):")

@dp.message(IntercityOrderState.price)
async def intercity_phone_ask(message: types.Message, state: FSMContext):
    await state.update_data(price=message.text)
    await state.set_state(IntercityOrderState.phone)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Телефон нөмірін бөлісу", request_contact=True)]],
        resize_keyboard=True
    )
    await message.answer("📞 Жүргізуші сізбен байланысу үшін **телефон нөміріңізді** жіберіңіз:", reply_markup=kb)

@dp.message(IntercityOrderState.phone, F.contact)
async def intercity_finish(message: types.Message, state: FSMContext):
    phone_number = message.contact.phone_number
    await save_or_update_client(message.from_user.id, message.from_user.full_name, phone_number)
    
    data = await state.get_data()
    await state.clear()
    
    order = await create_intercity_order(
        message.from_user.id, data['departure'], data['destination'],
        data['cargo'], data['price']
    )
    
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Қала ішіне көлік алу")],
            [KeyboardButton(text="🌍 Қалааралық жүк тасу")]
        ],
        resize_keyboard=True
    )
    
    await message.answer(f"✅ **Қалааралық тапсырыс қабылданды! (#{order.id})**\nЖүргізушілер чатына жіберілді.", reply_markup=kb, parse_mode="Markdown")
    
    text = (
        f"🌍 **[ҚАЛААРАЛЫҚ] | Заказ #{order.id}**\n\n"
        f"🛣 Бағыт: **{data['departure']} ➔ {data['destination']}**\n"
        f"📦 Жүк: {data['cargo']}\n"
        f"💵 Бағасы: **{data['price']} ₸**\n"
    )
    inline_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Заказды қабылдау", callback_data=f"accept_{order.id}")]])
    await bot.send_message(chat_id=ORDERS_CHAT_ID, text=text, reply_markup=inline_kb, parse_mode="Markdown")

# ================= 4. ЖҮРГІЗУШІ РЕЖИМІ =================
@dp.message(Command("driver"))
async def driver_reg_start(message: types.Message, state: FSMContext):
    await state.clear()
    is_reg = await check_driver_registered(message.from_user.id)
    
    if not is_reg:
        await state.set_state(DriverRegistration.phone)
        kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Телефон нөмірін бөлісу", request_contact=True)]], resize_keyboard=True)
        await message.answer("🛠 **Жүргізуші ретінде тіркелу.**\nТелефон нөміріңізді жіберіңіз:", reply_markup=kb, parse_mode="Markdown")
    else:
        await message.answer("🚚 Сіз жүргізуші ретінде тіркелгенсіз! Заказдарды арнадан көре аласыз.")

@dp.message(DriverRegistration.phone, F.contact)
async def reg_phone(message: types.Message, state: FSMContext):
    await state.update_data(phone=message.contact.phone_number)
    await state.set_state(DriverRegistration.car_model)
    await message.answer("Көлік маркасы қандай? (Мысалы: Газель, Спринтер):", reply_markup=ReplyKeyboardRemove())

@dp.message(DriverRegistration.car_model)
async def reg_model(message: types.Message, state: FSMContext):
    await state.update_data(car_model=message.text)
    await state.set_state(DriverRegistration.car_number)
    await message.answer("Көлік нөмірі қандай? (Мысалы: 123 ABC 17):")

@dp.message(DriverRegistration.car_number)
async def reg_finish(message: types.Message, state: FSMContext):
    await state.update_data(car_number=message.text)
    data = await state.get_data()
    
    await complete_driver_registration(
        message.from_user.id, 
        data.get('phone'), 
        data.get('car_model'), 
        data.get('car_number')
    )
    await state.clear()
    
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Қала ішіне көлік алу")],
            [KeyboardButton(text="🌍 Қалааралық жүк тасу")]
        ],
        resize_keyboard=True
    )
    await message.answer("✅ Жүргізуші болып тіркелдіңіз! Енді арнадағы [✅ Заказды қабылдау] батырмасын баса аласыз.", reply_markup=kb)

# ================= 5. ЗАКАЗ ҚАБЫЛДАУ ЖӘНЕ БАС ТАРТУ (CALLBACK) =================
@dp.callback_query(F.data.startswith('accept_'))
async def accept_order_handler(callback: CallbackQuery):
    is_reg = await check_driver_registered(callback.from_user.id)
    if not is_reg:
        await callback.answer("⚠️ Бұл батырманы басу үшін алдымен /driver арқылы жүргізуші болып тіркеліңіз!", show_alert=True)
        return

    order_id = int(callback.data.split('_')[1])
    success, msg, data = await process_order_acceptance(order_id, callback.from_user.id)
    
    if not success:
        await callback.answer(msg, show_alert=True)
        return

    await callback.answer("✅ Тапсырысты сәтті алдыңыз!")
    
    # Каналдағы батырма жойылып, тек жазу қалады
    await callback.message.edit_text(
        f"🔒 **БҰЛ ЗАКАЗДЫ АЛДЫ**\n\n"
        f"🚚 Жүргізуші: {data['driver_name']} [{data['car_number']}]", 
        parse_mode="Markdown", disable_web_page_preview=True
    )

    # Жүргізушіге клиент нөмірі мен "Келісе алмадым" батырмасы жеке чатқа барады
    cancel_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Келісе алмадым (Заказды қайтару)", callback_data=f"cancel_{order_id}")]])
    
    driver_msg = (
        f"✅ **Сіз #{data['order_id']} заказды қабылдадыңыз!**\n\n"
        f"👤 Клиент: {data['client_name']}\n"
        f"📞 Телефоны: `{data['client_phone']}`\n\n"
        f"🚨 **Дереу клиентке хабарласып, мекенжайды нақтылаңыз!**\n"
        f"Егер клиентпен келісе алмасаңыз, төмендегі батырманы басыңыз:"
    )
    await bot.send_message(data['driver_tg_id'], driver_msg, reply_markup=cancel_kb, parse_mode="Markdown")

    # Клиентке жүргізуші туралы ақпарат барады
    client_msg = (
        f"🎉 **Сіздің #{data['order_id']} тапсырысыңызға көлік табылды!**\n\n"
        f"👤 Жүргізуші: {data['driver_name']}\n"
        f"🚗 Көлігі: {data['car_model']} [{data['car_number']}]\n"
        f"📞 Жүргізуші сізге қазір хабарласады немесе өзіңіз байланысыңыз!"
    )
    await bot.send_message(data['client_tg_id'], client_msg, parse_mode="Markdown")

@dp.callback_query(F.data.startswith('cancel_'))
async def cancel_order_handler(callback: CallbackQuery):
    order_id = int(callback.data.split('_')[1])
    success = await cancel_driver_order(order_id, callback.from_user.id)
    
    if not success:
        await callback.answer("⚠️ Бұл заказдан бас тарта алмайсыз!", show_alert=True)
        return

    await callback.answer("🔄 Заказ бас тартылып, арнаға қайта шығарылды!")
    await callback.message.edit_text("❌ **Сіз бұл заказдан бас тарттыңыз. Заказ қайтадан активті күйге өтті.**", parse_mode="Markdown")

    order = await sync_to_async(Order.objects.select_related('client').get)(id=order_id)

    if order.order_type == 'city':
        city_name = "ШЫМКЕНТ" if order.city == 'shymkent' else "АЛМАТЫ"
        text = (
            f"🔄 **[ҚАЙТАДАН АКТИВТІ] [{city_name}] | Қала іші | Заказ #{order.id}**\n\n"
            f"📍 Қайдан: {order.pickup_address}\n"
            f"🎯 Қайда: **{order.dropoff_address}**\n"
            f"📦 Жүк: {order.cargo_description}\n"
            f"💵 Бағасы: **{order.price} ₸**\n"
        )
    else:
        text = (
            f"🔄 **[ҚАЙТАДАН АКТИВТІ] [ҚАЛААРАЛЫҚ] | Заказ #{order.id}**\n\n"
            f"🛣 Бағыт: **{order.departure_city} ➔ {order.destination_city}**\n"
            f"📦 Жүк: {order.cargo_description}\n"
            f"💵 Бағасы: **{order.price} ₸**\n"
        )

    inline_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Заказды қабылдау", callback_data=f"accept_{order.id}")]])
    await bot.send_message(chat_id=ORDERS_CHAT_ID, text=text, reply_markup=inline_kb, parse_mode="Markdown", disable_web_page_preview=True)

async def main():
    logging.basicConfig(level=logging.INFO)
    print("🤖 Бот іске қосылды (2GIS және Yandex карталары қосылды)...")
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())