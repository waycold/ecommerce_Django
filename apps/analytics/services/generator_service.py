"""
apps/analytics/services/generator_service.py

Synthetic dataset generator engine, configuration manager, and asynchronous background status tracker.
Includes production guardrails, cache-backed distributed locking, full transactional atomicity,
isolated PRNG seeding, and memory-chunked database insertions.
"""

import copy
import gc
import hashlib
import json
import math
import os
import random
import threading
import uuid
from bisect import bisect_right
from datetime import datetime, timedelta
from itertools import accumulate

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone
from faker import Faker

from apps.analytics.data_ingestion import get_amazon_data
from apps.catalog.attribute_mapping import map_details_to_attributes
from apps.catalog.models import (
    Brand,
    Category,
    Comments,
    EmbeddingSyncTask,
    Item,
    ItemEmbedding,
    ProductAttribute,
    Supplier,
    build_embedding_text,
)
from apps.orders.models import Order, OrderItem, OrderStatus, PaymentMethod, Profile

CATEGORIES_LIST = [
    "All_Beauty", "Amazon_Fashion", "Appliances", "Arts_Crafts_and_Sewing", "Automotive",
    "Baby_Products", "Beauty_and_Personal_Care", "Books", "CDs_and_Vinyl", "Cell_Phones_and_Accessories",
    "Clothing_Shoes_and_Jewelry", "Digital_Music", "Electronics", "Gift_Cards", "Grocery_and_Gourmet_Food",
    "Handmade_Products", "Health_and_Household", "Health_and_Personal_Care", "Home_and_Kitchen", "Industrial_and_Scientific",
    "Kindle_Store", "Magazine_Subscriptions", "Movies_and_TV", "Musical_Instruments", "Office_Products",
    "Patio_Lawn_and_Garden", "Pet_Supplies", "Software", "Sports_and_Outdoors", "Subscription_Boxes",
    "Tools_and_Home_Improvement", "Toys_and_Games", "Video_Games", "Unknown",
]

REQUIRED_TIER_KEYS = (
    "tier_1_best_sellers",
    "tier_2_steady_sellers",
    "tier_3_slow_sellers",
    "tier_4_long_tail",
)

PAID_ORDER_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
)

# Cache-backed distributed lock & status keys (multi-worker safe)
SIMULATOR_LOCK_KEY = "analytics:simulator:lock"
SIMULATOR_STATUS_KEY = "analytics:simulator:status"
SIMULATOR_LOCK_TTL = 1800    # 30 minutes
SIMULATOR_STATUS_TTL = 3600  # 1 hour


def _default_generation_status() -> dict:
    return {
        "is_running": False,
        "progress_pct": 0,
        "current_step": "Idle",
        "logs": [],
        "error": None,
        "completed_at": None,
        "stats": {},
    }


def _acquire_generation_lock() -> str | None:
    """Atomically acquire the distributed cache lock; returns lock token or None."""
    token = uuid.uuid4().hex
    if cache.add(SIMULATOR_LOCK_KEY, token, timeout=SIMULATOR_LOCK_TTL):
        return token
    return None


def _release_generation_lock(token: str | None) -> None:
    """Release the distributed cache lock only if still owned by `token`."""
    if not token:
        return
    if cache.get(SIMULATOR_LOCK_KEY) == token:
        cache.delete(SIMULATOR_LOCK_KEY)


def is_production_environment() -> bool:
    """
    Detects if the application is running in Production / Cloud (e.g. Render).
    """
    return bool(os.environ.get("RENDER") or os.environ.get("PRODUCTION") or not settings.DEBUG)


def is_prod_simulator_allowed() -> bool:
    """
    Returns True only when ALLOW_PROD_SIMULATOR=true (case-insensitive) is explicitly set.
    """
    return os.environ.get("ALLOW_PROD_SIMULATOR", "").strip().lower() == "true"


def is_simulator_execution_allowed() -> bool:
    """
    Allows destructive dataset regeneration in non-production environments,
    or in production only when ALLOW_PROD_SIMULATOR=true is explicitly enabled.
    """
    return (not is_production_environment()) or is_prod_simulator_allowed()


def get_config_filepath():
    base_dir = os.path.dirname(os.path.dirname(__file__))
    return os.path.join(base_dir, "data", "weights_config.json")


def _default_simulator_config() -> dict:
    return {
        "simulation_params": {
            "num_users": 5000,
            "monthly_inflation": 0.005,
            "foreign_ratio": 0.20,
            "seed": 42,
        },
        "product_tiers": {
            "tier_1_best_sellers": {"percentage_of_catalog": 0.01, "sales_weight": 0.50},
            "tier_2_steady_sellers": {"percentage_of_catalog": 0.09, "sales_weight": 0.30},
            "tier_3_slow_sellers": {"percentage_of_catalog": 0.30, "sales_weight": 0.15},
            "tier_4_long_tail": {"percentage_of_catalog": 0.60, "sales_weight": 0.05},
        },
        "category_weights": {
            **{cat: 0.5 for cat in CATEGORIES_LIST},
            "Electronics": 1.0,
            "Clothing_Shoes_and_Jewelry": 0.9,
            "Home_and_Kitchen": 1.0,
            "Books": 1.0,
            "Beauty_and_Personal_Care": 0.7,
        },
    }


def get_simulator_config() -> dict:
    """
    Reads dataset generation weights and simulation parameters from weights_config.json.
    """
    filepath = get_config_filepath()
    if os.path.exists(filepath):
        try:
            with open(filepath, encoding="utf-8") as f:
                config = json.load(f)
                if "simulation_params" not in config:
                    config["simulation_params"] = _default_simulator_config()["simulation_params"]
                return config
        except Exception as e:
            print(f"[Error] Reading weights_config.json: {e}")

    return _default_simulator_config()


def _is_finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _is_strict_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_simulator_config(config: dict) -> dict:
    """
    Strictly validates simulator configuration structure, types, and numeric bounds.
    Raises ValueError on any invalid field so malformed configs are never persisted.
    """
    if not isinstance(config, dict):
        raise ValueError("Configuration payload must be a JSON object.")

    sim_params = config.get("simulation_params")
    if not isinstance(sim_params, dict):
        raise ValueError("simulation_params must be a JSON object.")

    num_users = sim_params.get("num_users")
    if not _is_strict_int(num_users) or not (1 <= num_users <= 10000):
        raise ValueError("simulation_params.num_users must be an integer between 1 and 10000.")

    monthly_inflation = sim_params.get("monthly_inflation")
    if not _is_finite_number(monthly_inflation) or not (-0.5 <= float(monthly_inflation) <= 0.5):
        raise ValueError("simulation_params.monthly_inflation must be a finite number between -0.5 and 0.5.")

    foreign_ratio = sim_params.get("foreign_ratio")
    if not _is_finite_number(foreign_ratio) or not (0.0 <= float(foreign_ratio) <= 1.0):
        raise ValueError("simulation_params.foreign_ratio must be a finite number between 0.0 and 1.0.")

    seed = sim_params.get("seed")
    if not _is_strict_int(seed):
        raise ValueError("simulation_params.seed must be an integer.")

    product_tiers = config.get("product_tiers")
    if not isinstance(product_tiers, dict):
        raise ValueError("product_tiers must be a JSON object.")

    sales_weight_sum = 0.0
    t1_to_t3_pct_sum = 0.0
    for tier_key in REQUIRED_TIER_KEYS:
        tier_cfg = product_tiers.get(tier_key)
        if not isinstance(tier_cfg, dict):
            raise ValueError(f"product_tiers.{tier_key} must be a JSON object.")

        pct = tier_cfg.get("percentage_of_catalog")
        weight = tier_cfg.get("sales_weight")
        if not _is_finite_number(pct) or not (0.0 <= float(pct) <= 1.0):
            raise ValueError(
                f"product_tiers.{tier_key}.percentage_of_catalog must be a finite number between 0.0 and 1.0."
            )
        if not _is_finite_number(weight) or not (0.0 <= float(weight) <= 1.0):
            raise ValueError(
                f"product_tiers.{tier_key}.sales_weight must be a finite number between 0.0 and 1.0."
            )
        sales_weight_sum += float(weight)
        if tier_key != "tier_4_long_tail":
            t1_to_t3_pct_sum += float(pct)

    if t1_to_t3_pct_sum > 1.0 + 1e-6:
        raise ValueError("Sum of catalog percentages for tiers 1 to 3 must not exceed 1.0.")

    if abs(sales_weight_sum - 1.0) > 1e-4:
        raise ValueError(
            f"Sum of product_tiers sales_weight values must equal 1.0 (got {sales_weight_sum:.4f})."
        )

    category_weights = config.get("category_weights")
    if not isinstance(category_weights, dict):
        raise ValueError("category_weights must be a JSON object.")

    for cat_name, weight in category_weights.items():
        if not isinstance(cat_name, str) or not cat_name.strip():
            raise ValueError("category_weights keys must be non-empty strings.")
        if not _is_finite_number(weight) or float(weight) < 0.0:
            raise ValueError(f"category_weights.{cat_name} must be a finite number >= 0.")

    return config


def _merge_and_validate_config(new_config: dict) -> dict:
    if not isinstance(new_config, dict):
        raise ValueError("Configuration payload must be a JSON object.")

    merged = copy.deepcopy(get_simulator_config())

    for section in ("simulation_params", "product_tiers", "category_weights"):
        if section in new_config:
            section_val = new_config[section]
            if not isinstance(section_val, dict):
                raise ValueError(f"{section} must be a JSON object.")
            if section == "product_tiers":
                for tier_key, tier_val in section_val.items():
                    if not isinstance(tier_val, dict):
                        raise ValueError(f"product_tiers.{tier_key} must be a JSON object.")
                    merged[section].setdefault(tier_key, {})
                    merged[section][tier_key].update(tier_val)
            else:
                merged[section].update(section_val)

    return validate_simulator_config(merged)


def save_simulator_config(new_config: dict) -> dict:
    """
    Validates, updates, and persists simulation parameters and weights to weights_config.json.
    """
    validated_config = _merge_and_validate_config(new_config)

    filepath = get_config_filepath()
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(validated_config, f, ensure_ascii=False, indent=2)

    return validated_config


def get_generation_progress() -> dict:
    """
    Returns a safe copy of current dataset generation status from shared cache.
    """
    status = cache.get(SIMULATOR_STATUS_KEY)
    if isinstance(status, dict):
        return copy.deepcopy(status)
    return _default_generation_status()


def _set_generation_status(status: dict) -> None:
    cache.set(SIMULATOR_STATUS_KEY, status, timeout=SIMULATOR_STATUS_TTL)


def update_progress(pct: int, step: str, log_msg: str = None, error: str = None):
    status = get_generation_progress()
    status["progress_pct"] = pct
    status["current_step"] = step
    if log_msg:
        timestamp = datetime.now().strftime("%H:%M:%S")
        status["logs"].append(f"[{timestamp}] {log_msg}")
    if error:
        status["error"] = error
        status["is_running"] = False
    _set_generation_status(status)


class _DeterministicMultiLocaleFaker:
    """
    Deterministic multi-locale Faker proxy.
    Faker(['es_ES', 'es_AR']).seed_instance(seed) does not seed Faker's module-level
    locale selector; routing locale choice through the isolated `rng` guarantees full
    reproducibility without mutating global PRNG state.
    """

    def __init__(self, locales: list[str], seed: int, rng: random.Random):
        self._factories = []
        for idx, locale in enumerate(locales):
            factory = Faker(locale)
            factory.seed_instance(seed + idx)
            self._factories.append(factory)
        self._rng = rng

    def __getattr__(self, name: str):
        eligible = [factory for factory in self._factories if hasattr(factory, name)]
        if not eligible:
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
        return getattr(self._rng.choice(eligible), name)


def _weighted_sample_without_replacement(
    population: list,
    weights: list[float],
    k: int,
    rng: random.Random,
    cum_weights: list[float] | None = None,
) -> list:
    """
    Exact sequential weighted sampling without replacement.
    Uses O(k log N) rejection via cumulative weights with exact iterative fallback
    when remaining pool is small or heavily skewed.
    """
    n = len(population)
    k = min(k, n)
    if k <= 0:
        return []
    if k == n:
        return list(population)

    if cum_weights is None:
        cum_weights = list(accumulate(weights))
    total_w = cum_weights[-1] if cum_weights else 0.0
    if total_w <= 0.0:
        return rng.sample(population, k)

    chosen_indices: list[int] = []
    chosen_set: set[int] = set()

    # Fast rejection path (mathematically equivalent to conditional draw without replacement)
    max_attempts = k * 4
    attempts = 0
    while len(chosen_indices) < k and attempts < max_attempts:
        attempts += 1
        pick = rng.random() * total_w
        idx = bisect_right(cum_weights, pick)
        if idx >= n:
            idx = n - 1
        if idx not in chosen_set and weights[idx] > 0:
            chosen_set.add(idx)
            chosen_indices.append(idx)

    # Exact iterative fallback for any remaining draws
    if len(chosen_indices) < k:
        remaining_indices = [i for i in range(n) if i not in chosen_set]
        remaining_weights = [weights[i] for i in remaining_indices]
        while len(chosen_indices) < k and remaining_indices:
            rem_total = sum(remaining_weights)
            if rem_total <= 0.0:
                pos = rng.randrange(len(remaining_indices))
            else:
                pick = rng.random() * rem_total
                running = 0.0
                pos = len(remaining_indices) - 1
                for p_idx, w in enumerate(remaining_weights):
                    running += w
                    if pick <= running:
                        pos = p_idx
                        break
            chosen_indices.append(remaining_indices.pop(pos))
            remaining_weights.pop(pos)

    return [population[i] for i in chosen_indices]


def generate_dataset_pipeline(
    config_override: dict = None,
    seed: int = None,
    num_users: int = None,
    reference_date: datetime = None,
    console_callback=None,
    _lock_token: str = None,
):
    """
    Core dataset generator engine based on Amazon Reviews 2023 metadata.
    Runs purge and regeneration inside a single atomic DB transaction with
    cache-backed locking, isolated PRNG state, and memory-chunked insertions.
    """
    if not is_simulator_execution_allowed():
        raise PermissionError(
            "Synthetic dataset regeneration is disabled in production environments. "
            "Set ALLOW_PROD_SIMULATOR=true explicitly to allow destructive regeneration."
        )

    lock_token = _lock_token
    if lock_token is None:
        lock_token = _acquire_generation_lock()
        if lock_token is None:
            raise RuntimeError("Dataset generation is already in progress.")

    initial_status = _default_generation_status()
    initial_status["is_running"] = True
    initial_status["current_step"] = "Initializing generation engine..."
    _set_generation_status(initial_status)

    def log(msg):
        if console_callback:
            console_callback(msg)

    try:
        if config_override is not None:
            config = save_simulator_config(config_override)
        else:
            config = get_simulator_config()

        sim_params = config.get("simulation_params", {})
        if num_users is None:
            num_users = int(sim_params.get("num_users", 5000))
        else:
            num_users = max(1, int(num_users))
        monthly_inflation = float(sim_params.get("monthly_inflation", 0.005))
        foreign_ratio = float(sim_params.get("foreign_ratio", 0.20))

        # Adaptive Server Guardrail Limit for Web / Production Environments
        if is_production_environment() and num_users > 1000:
            log(
                f"[Server Guardrail] Capping web user generation from {num_users} "
                "to 1,000 for server RAM optimization."
            )
            num_users = 1000

        if seed is None:
            seed = int(sim_params.get("seed", 42))

        if reference_date is not None:
            end_date = reference_date
            if settings.USE_TZ and timezone.is_naive(end_date):
                end_date = timezone.make_aware(end_date, timezone.get_current_timezone())
        else:
            end_date = timezone.now()

        update_progress(
            5,
            "Setting up random seed and loading parameters",
            f"Engine started with Seed: {seed} (Users: {num_users})",
        )
        log(f"Generating data using seed: {seed}")

        # Isolated PRNG & deterministic multi-locale Faker (never mutate global random state)
        rng = random.Random(seed)
        fake = _DeterministicMultiLocaleFaker(["es_ES", "es_AR"], seed, rng)

        data_dir = os.path.dirname(get_config_filepath())

        update_progress(10, "Ingesting Amazon Reviews dataset cache...", "Loading product catalog metadata...")
        amazon_data = get_amazon_data(data_dir, limit_meta=65, limit_reviews=100)
        products = amazon_data["products"]
        reviews = amazon_data["reviews"]

        models_to_purge = [
            OrderItem, Order, Comments, ProductAttribute, ItemEmbedding, EmbeddingSyncTask,
            Item, Category, Brand, Supplier, Profile,
        ]
        db_tables = [m._meta.db_table for m in models_to_purge]

        total_orders_counter = 0
        total_items_counter = 0

        # Single atomic transaction wrapping purge + full regeneration (all-or-nothing)
        with transaction.atomic():
            update_progress(18, "Clearing previous database records...", "Purging old sales, items, users & profiles...")
            log("1. Purging existing database records...")

            with connection.cursor() as cursor:
                if connection.vendor == "postgresql":
                    tbl_str = ", ".join([f'"{t}"' for t in db_tables])
                    cursor.execute(f"TRUNCATE TABLE {tbl_str} RESTART IDENTITY CASCADE;")
                    cursor.execute("DELETE FROM auth_user WHERE is_superuser = false;")
                elif connection.vendor == "sqlite":
                    # Delete in FK dependency order so foreign_keys constraints stay active
                    # inside the transaction without needing PRAGMA foreign_keys = OFF.
                    for tbl in db_tables:
                        quoted_tbl = connection.ops.quote_name(tbl)
                        cursor.execute(f"DELETE FROM {quoted_tbl};")  # noqa: S608
                    User.objects.exclude(is_superuser=True).delete()
                else:
                    for m in models_to_purge:
                        m.objects.all().delete()
                    User.objects.exclude(is_superuser=True).delete()

            gc.collect()

            update_progress(25, "Creating Categories & Suppliers...", f"Generating {len(CATEGORIES_LIST)} categories...")
            log("2. Creating Categories & Suppliers...")
            Category.objects.bulk_create([Category(name=name) for name in CATEGORIES_LIST])
            cats_db = {c.name: c for c in Category.objects.all()}

            unique_brands = sorted({p["brand"][:100] for p in products})
            if "Generic" not in unique_brands:
                unique_brands.append("Generic")

            Brand.objects.bulk_create([Brand(name=name[:100]) for name in unique_brands])
            brands_db = {b.name: b for b in Brand.objects.all()}

            num_suppliers = 50
            countries_pool = ["United States"] * 6 + ["Canada", "United Kingdom", "Germany", "China", "Japan"]
            Supplier.objects.bulk_create(
                [Supplier(name=fake.company(), country=rng.choice(countries_pool)) for _ in range(num_suppliers)]
            )
            suppliers_db = list(Supplier.objects.all())

            supplier_weights = [1.0 / (i ** 1.5) for i in range(1, num_suppliers + 1)]

            update_progress(35, "Generating Catalog Items from Amazon metadata...", f"Processing {len(products)} products...")
            log("3. Generating Catalog Items from Amazon metadata...")
            cat_valid_prices = {}
            for p in products:
                p_val = p.get("price")
                if p_val is not None and 0.50 <= float(p_val) <= 500.0:
                    cat_valid_prices.setdefault(p.get("category") or "Unknown", []).append(float(p_val))

            item_objs = []
            for idx, p in enumerate(products):
                raw_price = p.get("price")
                if raw_price is None or float(raw_price) <= 0:
                    pool = cat_valid_prices.get(p.get("category") or "Unknown")
                    if pool:
                        med = sorted(pool)[len(pool) // 2]
                        jitter = math.exp(rng.gauss(0, 0.35))
                        price = round(max(5.00, min(med * jitter, 250.00)), 2)
                    else:
                        price = round(math.exp(rng.gauss(3.2, 0.65)), 2)
                        price = max(5.00, min(price, 250.00))
                else:
                    price = round(float(raw_price), 2)

                cost = round(price * rng.uniform(0.45, 0.80), 2)
                if cost <= 0:
                    cost = round(max(0.01, price * 0.5), 2)
                if cost >= price:
                    cost = round(max(0.01, price - 0.01), 2)
                cat = cats_db.get(p["category"], cats_db.get("Unknown", None))
                brand = brands_db.get(p["brand"][:100], brands_db.get("Generic", None))
                sup = rng.choices(suppliers_db, weights=supplier_weights)[0]

                item_objs.append(
                    Item(
                        title=p["title"][:300],
                        description=p["description"][:4000] if p["description"] else "No description",
                        price=price,
                        cost=cost,
                        stock=rng.randint(0, 500),
                        minimum_stock=rng.randint(10, 50),
                        category=cat,
                        supplier=sup,
                        brand=brand,
                        external_id=p["parent_asin"][:64] if p.get("parent_asin") else None,
                        slug=f"item-{idx}-{rng.randint(1000, 9999)}",
                        is_active=rng.choices([True, False], weights=[0.95, 0.05])[0],
                    )
                )

            Item.objects.bulk_create(item_objs, batch_size=500)
            # Preload both category and brand to avoid N+1 queries in Step 3c
            items_db = list(Item.objects.select_related("category", "brand").order_by("id"))
            asin_to_item = {products[idx]["parent_asin"]: item for idx, item in enumerate(items_db)}

            update_progress(
                38,
                "Mapping product attributes...",
                "Deriving ProductAttribute rows from Amazon metadata details...",
            )
            log("3b. Mapping raw Amazon 'details' into ProductAttribute rows...")
            all_attrs = []
            for idx, item in enumerate(items_db):
                details = products[idx].get("details", {})
                all_attrs.extend(map_details_to_attributes(item, details))
            ProductAttribute.objects.bulk_create(all_attrs, batch_size=1000)
            log(f"   -> Created {len(all_attrs)} ProductAttribute rows.")

            update_progress(
                39,
                "Queuing embedding sync tasks...",
                "Seeding EmbeddingSyncTask rows for the Gateway to process...",
            )
            log("3c. Seeding EmbeddingSyncTask rows for newly created items...")
            sync_tasks = [
                EmbeddingSyncTask(
                    item=item,
                    content_hash=hashlib.sha256(build_embedding_text(item).encode("utf-8")).hexdigest(),
                )
                for item in items_db
            ]
            EmbeddingSyncTask.objects.bulk_create(sync_tasks, batch_size=1000)
            log(f"   -> Created {len(sync_tasks)} EmbeddingSyncTask rows.")

            # Restrict sellable pool strictly to active catalog items
            active_items_db = [itm for itm in items_db if itm.is_active]
            num_active_items = len(active_items_db)
            tier_configs = config.get("product_tiers", {})
            cat_weights = config.get("category_weights", {})

            active_items_db.sort(
                key=lambda itm: (
                    rng.random()
                    ** (
                        1.0
                        / max(
                            0.05,
                            float(cat_weights.get(itm.category.name if itm.category else "Unknown", 0.5)),
                        )
                    )
                ),
                reverse=True,
            )

            t1_pct = float(tier_configs.get("tier_1_best_sellers", {}).get("percentage_of_catalog", 0.01))
            t2_pct = float(tier_configs.get("tier_2_steady_sellers", {}).get("percentage_of_catalog", 0.09))
            t3_pct = float(tier_configs.get("tier_3_slow_sellers", {}).get("percentage_of_catalog", 0.30))

            t1_count = int(num_active_items * t1_pct)
            t2_count = int(num_active_items * t2_pct)
            t3_count = int(num_active_items * t3_pct)
            t4_count = num_active_items - t1_count - t2_count - t3_count

            t1_w = float(tier_configs.get("tier_1_best_sellers", {}).get("sales_weight", 0.50)) / max(1, t1_count)
            t2_w = float(tier_configs.get("tier_2_steady_sellers", {}).get("sales_weight", 0.30)) / max(1, t2_count)
            t3_w = float(tier_configs.get("tier_3_slow_sellers", {}).get("sales_weight", 0.15)) / max(1, t3_count)
            t4_w = float(tier_configs.get("tier_4_long_tail", {}).get("sales_weight", 0.05)) / max(1, t4_count)

            items_sales_weights = []
            tier1_item_ids = set()
            for idx, item in enumerate(active_items_db):
                if idx < t1_count:
                    base_w = t1_w
                    tier1_item_ids.add(item.id)
                elif idx < t1_count + t2_count:
                    base_w = t2_w
                elif idx < t1_count + t2_count + t3_count:
                    base_w = t3_w
                else:
                    base_w = t4_w

                cat_multiplier = float(cat_weights.get(item.category.name if item.category else "Unknown", 1.0))
                items_sales_weights.append(base_w * max(0.01, cat_multiplier))

            cum_sales_weights = list(accumulate(items_sales_weights))

            avg_orders_per_user = 0.75 * (2.2 / (2.2 - 1))
            avg_items_per_order = 3.0
            avg_qty_per_line = 2.0
            expected_total_units_sold = num_users * avg_orders_per_user * avg_items_per_order * avg_qty_per_line
            total_sales_weight = sum(items_sales_weights) or 1.0
            stock_safety_buffer = 1.5

            for idx, item in enumerate(active_items_db):
                expected_units_for_item = expected_total_units_sold * (items_sales_weights[idx] / total_sales_weight)
                tier_based_stock = math.ceil(expected_units_for_item * stock_safety_buffer)
                item.stock = max(item.stock, tier_based_stock)
            if active_items_db:
                Item.objects.bulk_update(active_items_db, ["stock"], batch_size=1000)

            update_progress(
                50,
                f"Generating {num_users} Users & Profiles...",
                f"Creating user base with {foreign_ratio * 100:.0f}% international ratio...",
            )
            log("4. Generating Users & Profiles...")
            user_objs = []
            username_to_gender = {}
            for i in range(num_users):
                uname = f"user_{i}_{rng.randint(10000, 99999)}"
                user_joined = end_date - timedelta(days=rng.randint(730, 900), hours=rng.randint(0, 23))

                gender = rng.choices(["M", "F", "O"], weights=[0.48, 0.48, 0.04])[0]
                if gender == "M":
                    first_name = fake.first_name_male()[:30]
                elif gender == "F":
                    first_name = fake.first_name_female()[:30]
                else:
                    first_name = fake.first_name()[:30]

                u = User(
                    username=uname,
                    email=fake.email(),
                    first_name=first_name,
                    last_name=fake.last_name()[:30],
                    date_joined=user_joined,
                )
                user_objs.append(u)
                username_to_gender[uname] = gender

            User.objects.bulk_create(user_objs, batch_size=1000)
            users_db = list(User.objects.exclude(is_superuser=True).order_by("id"))

            profile_objs = []
            for user in users_db:
                is_foreign = rng.random() < foreign_ratio
                if is_foreign:
                    country = rng.choice(["Canada", "United Kingdom", "Germany", "Australia", "Japan", "Argentina", "Brazil"])
                    province = fake.state()
                else:
                    country = "United States"
                    province = rng.choice(["California", "New York", "Texas", "Florida", "Illinois"])

                gender = username_to_gender.get(user.username)
                profile_objs.append(
                    Profile(
                        user=user,
                        phone=fake.phone_number()[:30],
                        address_line=fake.street_address()[:255],
                        city=fake.city()[:100],
                        province=province[:100],
                        zip_code=fake.postcode()[:20],
                        country=country[:100],
                        birth_date=fake.date_of_birth(minimum_age=18, maximum_age=80),
                        gender=gender,
                    )
                )

            Profile.objects.bulk_create(profile_objs, batch_size=1000)
            profile_dict = {p.user_id: p for p in profile_objs}

            # MEMORY CHUNKING FOR ORDERS AND ORDERITEMS
            update_progress(65, "Simulating Orders with Memory Chunking...", "Inserting in streaming chunks of 500 orders...")
            log("5. Simulating Orders with Memory Chunking...")

            user_order_counts = []
            for _ in range(num_users):
                if rng.random() < 0.25:
                    user_order_counts.append(0)
                else:
                    user_order_counts.append(int(rng.paretovariate(2.2)))

            units_sold_per_item = {}
            chunk_orders = []
            chunk_start_dates = []
            chunk_items_data = []

            def flush_order_chunk():
                nonlocal total_orders_counter, total_items_counter
                if not chunk_orders:
                    return

                chunk_len = len(chunk_orders)
                # Use PKs returned directly by bulk_create (PostgreSQL & SQLite >= 3.35)
                created_orders = Order.objects.bulk_create(chunk_orders, batch_size=500)

                # Backfill historical start_date (auto_now_add overwrites start_date during insert)
                orders_to_backfill = []
                for idx, order in enumerate(created_orders):
                    if idx < len(chunk_start_dates) and chunk_start_dates[idx] is not None:
                        order.start_date = chunk_start_dates[idx]
                        orders_to_backfill.append(order)
                if orders_to_backfill:
                    Order.objects.bulk_update(orders_to_backfill, ["start_date"], batch_size=500)

                chunk_order_item_objs = []
                for idx, order in enumerate(created_orders):
                    if idx < len(chunk_items_data):
                        for data in chunk_items_data[idx]:
                            chunk_order_item_objs.append(
                                OrderItem(
                                    order=order,
                                    item=data["item"],
                                    quantity=data["qty"],
                                    unit_price=data["price"],
                                    unit_cost=data["cost"],
                                    subtotal=data["subtotal"],
                                )
                            )

                OrderItem.objects.bulk_create(chunk_order_item_objs, batch_size=1000)

                total_orders_counter += chunk_len
                total_items_counter += len(chunk_order_item_objs)

                chunk_orders.clear()
                chunk_start_dates.clear()
                chunk_items_data.clear()
                gc.collect()

            payment_method_values = [pm.value for pm in PaymentMethod]

            if active_items_db:
                for u_idx, user in enumerate(users_db):
                    orders_to_create = user_order_counts[u_idx]
                    if orders_to_create == 0:
                        continue

                    profile = profile_dict.get(user.id)
                    is_intl = profile.is_international() if profile else False
                    user_has_pending = False

                    for _ in range(orders_to_create):
                        while True:
                            days_ago = rng.randint(0, 730)
                            test_date = end_date - timedelta(
                                days=days_ago,
                                hours=rng.randint(0, 23),
                                minutes=rng.randint(0, 59),
                                seconds=rng.randint(0, 59),
                            )
                            month = test_date.month
                            weight = 1.0
                            if month == 11:
                                weight = 1.4
                            elif month == 12:
                                weight = 1.8
                            elif month == 7:
                                weight = 1.15
                            elif month == 1:
                                weight = 0.75

                            if rng.random() < weight / 1.8 and test_date >= user.date_joined:
                                order_date = test_date
                                break

                        status = rng.choices(
                            [
                                OrderStatus.DELIVERED,
                                OrderStatus.SHIPPED,
                                OrderStatus.PAID,
                                OrderStatus.CANCELED,
                                OrderStatus.PENDING,
                            ],
                            weights=[0.6, 0.1, 0.1, 0.1, 0.1],
                        )[0]
                        if status == OrderStatus.PENDING:
                            if user_has_pending:
                                status = rng.choice(
                                    [OrderStatus.PAID, OrderStatus.DELIVERED, OrderStatus.CANCELED]
                                )
                            else:
                                user_has_pending = True

                        months_ago = days_ago / 30.0
                        inflation_factor = (1 + monthly_inflation) ** months_ago

                        num_items_in_order = min(rng.randint(1, 5), num_active_items)
                        selected_items = _weighted_sample_without_replacement(
                            active_items_db,
                            items_sales_weights,
                            num_items_in_order,
                            rng,
                            cum_weights=cum_sales_weights,
                        )

                        subtotal = 0.0
                        items_for_this_order = []
                        counts_towards_stock = status in PAID_ORDER_STATUSES
                        for itm in selected_items:
                            qty = rng.randint(1, 3)
                            past_price = max(1.0, round(float(itm.price) / inflation_factor, 2))
                            past_cost = max(0.5, round(float(itm.cost) / inflation_factor, 2))
                            it_subtotal = round(past_price * qty, 2)
                            subtotal += it_subtotal

                            if counts_towards_stock:
                                units_sold_per_item[itm.id] = units_sold_per_item.get(itm.id, 0) + qty

                            items_for_this_order.append(
                                {
                                    "item": itm,
                                    "qty": qty,
                                    "price": past_price,
                                    "cost": past_cost,
                                    "subtotal": it_subtotal,
                                }
                            )

                        discount = 0.0
                        discount_code = None
                        if rng.random() < 0.2:
                            discount_code = rng.choice(["DESC10", "PROMO10", "OFF10"])
                            if discount_code in ["DESC10", "PROMO10"]:
                                discount = round(subtotal * 0.10, 2)
                            else:
                                # Exact parity with Order.recalculate_discount()
                                discount = round(min(10.00, subtotal), 2)

                        shipping_cost = float(
                            settings.INTERNATIONAL_SHIPPING_COST if is_intl else settings.DOMESTIC_SHIPPING_COST
                        )
                        # Global free shipping parity with Order.calculate_total(); shipping_cost stays stored for BI.
                        total = round(max(0.0, subtotal - discount), 2)

                        chunk_orders.append(
                            Order(
                                user=user,
                                status=status,
                                payment_method=rng.choice(payment_method_values),
                                discount_code=discount_code,
                                discount=discount,
                                shipping_cost=shipping_cost,
                                total=total,
                                ordered_date=None if status == OrderStatus.PENDING else order_date,
                            )
                        )
                        chunk_start_dates.append(order_date)
                        chunk_items_data.append(items_for_this_order)

                        if len(chunk_orders) >= 500:
                            flush_order_chunk()

                flush_order_chunk()

                # Decrement stock based only on paid/shipped/delivered sales
                for itm in active_items_db:
                    sold_qty = units_sold_per_item.get(itm.id, 0)
                    itm.stock = max(0, itm.stock - sold_qty)
                Item.objects.bulk_update(active_items_db, ["stock"], batch_size=1000)

                tier1_final_stocks = [itm.stock for itm in active_items_db if itm.id in tier1_item_ids]
                zero_stock_best_sellers = [
                    itm.id for itm in active_items_db if itm.id in tier1_item_ids and itm.stock == 0
                ]
                if zero_stock_best_sellers:
                    log(
                        f"[Warning] {len(zero_stock_best_sellers)}/{len(tier1_item_ids)} "
                        f"tier-1 best-seller item(s) ended the simulation with stock=0: {zero_stock_best_sellers}"
                    )
                elif tier1_final_stocks:
                    log(
                        f"   -> Stock/tier consistency check passed: all {len(tier1_item_ids)} tier-1 best-sellers ended "
                        f"with stock > 0 (min={min(tier1_final_stocks)}, "
                        f"avg={sum(tier1_final_stocks) / len(tier1_final_stocks):.0f}, "
                        f"max={max(tier1_final_stocks)})."
                    )

            update_progress(92, "Generating Reviews & Comments...", "Ensuring rating coverage across all categories...")
            log("6. Generating Reviews & Comments...")
            comment_objs = []
            used_pairs = set()

            items_by_cat = {}
            for item in items_db:
                cname = item.category.name if item.category else "Unknown"
                items_by_cat.setdefault(cname, []).append(item)

            reviews_by_cat = {}
            for rev in reviews:
                cname = rev.get("category", "Unknown")
                reviews_by_cat.setdefault(cname, []).append(rev)

            sample_bodies = [
                "Excelente producto, cumplió con todas mis expectativas.",
                "Buena relación calidad-precio. Llegó a tiempo y bien empaquetado.",
                "Muy satisfecho con la compra, funciona de maravilla.",
                "Calidad garantizada, lo recomiendo totalmente.",
                "Un producto muy práctico y duradero. Volvería a comprarlo.",
            ]

            if users_db:
                for cat_name in cats_db:
                    cat_items = items_by_cat.get(cat_name, [])
                    if not cat_items:
                        continue

                    cat_reviews = reviews_by_cat.get(cat_name, [])
                    count_to_create = max(2, min(5, len(cat_reviews) if cat_reviews else 3))

                    for i in range(count_to_create):
                        usr = rng.choice(users_db)

                        real_item = None
                        if i < len(cat_reviews) and cat_reviews[i].get("text"):
                            real_item = asin_to_item.get(cat_reviews[i].get("parent_asin"))

                        if real_item is not None:
                            target_item = real_item
                            body_text = cat_reviews[i]["text"][:1000]
                            rating_val = int(cat_reviews[i].get("rating", rng.randint(4, 5)))
                        else:
                            target_item = rng.choice(cat_items)
                            body_text = rng.choice(sample_bodies)
                            rating_val = rng.randint(3, 5)

                        pair = (usr.id, target_item.id)
                        if pair not in used_pairs:
                            used_pairs.add(pair)
                            comment_objs.append(
                                Comments(
                                    user=usr,
                                    item=target_item,
                                    body=body_text,
                                    rating=rating_val,
                                    likes=rng.randint(0, 100),
                                )
                            )

                for rev in reviews:
                    item = asin_to_item.get(rev["parent_asin"])
                    if not item:
                        continue

                    usr = rng.choice(users_db)
                    pair = (usr.id, item.id)
                    if pair not in used_pairs:
                        used_pairs.add(pair)
                        comment_objs.append(
                            Comments(
                                user=usr,
                                item=item,
                                body=rev["text"][:1000] if rev["text"] else "Excelente producto",
                                rating=int(rev.get("rating", 5)),
                                likes=rng.randint(0, 100),
                            )
                        )

                Comments.objects.bulk_create(comment_objs, batch_size=1000)
            gc.collect()

        # Invalidate caches only after the atomic transaction has committed
        from apps.analytics.services.kpi_service import invalidate_dashboard_cache

        invalidate_dashboard_cache()

        summary_msg = (
            f"Dataset generated: {len(items_db)} Items, {len(users_db)} Users, "
            f"{total_orders_counter} Orders, {total_items_counter} OrderItems."
        )
        update_progress(100, "Dataset generation complete!", summary_msg)
        log(summary_msg)

        final_status = get_generation_progress()
        final_status["is_running"] = False
        final_status["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        final_status["stats"] = {
            "items": len(items_db),
            "users": len(users_db),
            "orders": total_orders_counter,
            "order_items": total_items_counter,
            "seed": seed,
        }
        _set_generation_status(final_status)

    except Exception as e:
        error_msg = f"Generation error: {str(e)}"
        update_progress(0, "Error", error=error_msg)
        log(f"[Error] {error_msg}")
        raise
    finally:
        _release_generation_lock(lock_token)


def start_async_dataset_generation(config_override: dict = None, seed: int = None) -> bool:
    """
    Launches dataset generation in a background thread for HTTP non-blocking processing.
    Uses a cache-backed distributed lock so concurrent requests across workers get 409 Conflict.
    """
    if not is_simulator_execution_allowed():
        raise PermissionError(
            "Synthetic dataset regeneration is disabled in production environments. "
            "Set ALLOW_PROD_SIMULATOR=true explicitly to allow destructive regeneration."
        )

    if config_override is not None:
        # Validate synchronously before acquiring lock or spawning background thread
        _merge_and_validate_config(config_override)

    lock_token = _acquire_generation_lock()
    if lock_token is None:
        return False

    initial_status = _default_generation_status()
    initial_status["is_running"] = True
    initial_status["current_step"] = "Initializing generation engine..."
    _set_generation_status(initial_status)

    try:
        thread = threading.Thread(
            target=generate_dataset_pipeline,
            kwargs={
                "config_override": config_override,
                "seed": seed,
                "_lock_token": lock_token,
            },
            daemon=True,
        )
        thread.start()
    except Exception:
        _release_generation_lock(lock_token)
        raise

    return True
