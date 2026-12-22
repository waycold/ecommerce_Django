from decimal import Decimal
import pytest
from django.conf import settings
from apps.catalog.models import Brand, Category, Item, Supplier
from apps.catalog.services import (
    detect_category_synonym_and_price_intent,
    normalize_and_tokenize_query,
    search_catalog_service,
)


@pytest.fixture
def catalog_setup(db):
    """
    Fixture creating a structured catalog dataset for testing search, filtering, and availability.
    """
    cat_laptops = Category.objects.create(name="Laptops")
    cat_peripherals = Category.objects.create(name="Peripherals")
    cat_cpus = Category.objects.create(name="Processors")

    brand_asus = Brand.objects.create(name="Asus")
    brand_corsair = Brand.objects.create(name="Corsair")
    brand_logitech = Brand.objects.create(name="Logitech")
    brand_intel = Brand.objects.create(name="Intel")

    supplier = Supplier.objects.create(name="GlobalTech", country="USA")

    item_laptop = Item.objects.create(
        title="Gaming Laptop ROG Strix",
        description="High-end portable powerhouse machine",
        price=Decimal("2200.00"),
        cost=Decimal("1800.00"),
        stock=5,
        category=cat_laptops,
        brand=brand_asus,
        supplier=supplier,
        is_active=True,
    )

    item_keyboard = Item.objects.create(
        title="Mechanical Keyboard RGB",
        description="Cherry MX tactile switches for typing",
        price=Decimal("150.00"),
        cost=Decimal("90.00"),
        stock=12,
        category=cat_peripherals,
        brand=brand_corsair,
        supplier=supplier,
        is_active=True,
    )

    item_mouse = Item.objects.create(
        title="Wireless Gaming Mouse",
        description="Ultra-lightweight gaming sensor",
        price=Decimal("80.00"),
        cost=Decimal("45.00"),
        stock=0,  # Out of stock
        category=cat_peripherals,
        brand=brand_logitech,
        supplier=supplier,
        is_active=True,
    )

    item_cpu = Item.objects.create(
        title="Core i9-13900K Processor",
        description="Flagship 24-core desktop processor",
        price=Decimal("580.00"),
        cost=Decimal("460.00"),
        stock=8,
        category=cat_cpus,
        brand=brand_intel,
        supplier=supplier,
        is_active=True,
    )

    item_inactive = Item.objects.create(
        title="Discontinued Laptop Ultra",
        description="Deprecated legacy laptop",
        price=Decimal("999.00"),
        cost=Decimal("800.00"),
        stock=10,
        category=cat_laptops,
        brand=brand_asus,
        supplier=supplier,
        is_active=False,  # Inactive item
    )

    return {
        'cat_laptops': cat_laptops,
        'cat_peripherals': cat_peripherals,
        'cat_cpus': cat_cpus,
        'brand_asus': brand_asus,
        'brand_corsair': brand_corsair,
        'brand_logitech': brand_logitech,
        'brand_intel': brand_intel,
        'supplier': supplier,
        'item_laptop': item_laptop,
        'item_keyboard': item_keyboard,
        'item_mouse': item_mouse,
        'item_cpu': item_cpu,
        'item_inactive': item_inactive,
    }


class TestQueryNormalizationAndTokenization:
    """
    Unit tests for normalize_and_tokenize_query service helper.
    """

    def test_normalize_empty_and_none_queries(self):
        cleaned, tokens = normalize_and_tokenize_query(None)
        assert cleaned == ""
        assert tokens == []

        cleaned, tokens = normalize_and_tokenize_query("")
        assert cleaned == ""
        assert tokens == []

        cleaned, tokens = normalize_and_tokenize_query("    ")
        assert cleaned == ""
        assert tokens == []

    def test_normalize_removes_price_prefix(self):
        cleaned, tokens = normalize_and_tokenize_query("Gaming Laptop ROG (Precio: $1499.99)")
        assert "Precio:" not in cleaned
        assert "1499.99" in cleaned
        assert "$" not in cleaned
        assert "(" not in cleaned and ")" not in cleaned
        assert "Gaming" in tokens
        assert "Laptop" in tokens
        assert "ROG" in tokens

    def test_normalize_filters_stop_words(self):
        query = "hola, busco una laptop para gaming con el mejor precio"
        cleaned, tokens = normalize_and_tokenize_query(query)
        lowered = [t.lower() for t in tokens]
        assert "hola" not in lowered
        assert "una" not in lowered
        assert "para" not in lowered
        assert "con" not in lowered
        assert "el" not in lowered
        assert "precio" not in lowered
        assert "laptop" in lowered
        assert "gaming" in lowered

    def test_normalize_strips_punctuation_characters(self):
        query = 'Core i9-13900K! "Processor": ($580.00)?'
        cleaned, tokens = normalize_and_tokenize_query(query)
        assert "!" not in cleaned
        assert '"' not in cleaned
        assert ":" not in cleaned
        assert "$" not in cleaned
        assert "?" not in cleaned
        assert "Core" in tokens
        assert "i9-13900K" in tokens
        assert "Processor" in tokens


@pytest.mark.django_db
class TestCatalogSearchContract:
    """
    Consolidated contract and refinement test suite for Catalog Search API
    (GET /api/v1/internal/catalog/search/).
    """

    SEARCH_URL = '/api/v1/internal/catalog/search/'

    def test_catalog_search_unauthorized_missing_secret(self, client):
        """
        Requesting catalog search without X-Internal-Secret returns 401 Unauthorized.
        """
        response = client.get(self.SEARCH_URL)
        assert response.status_code == 401
        data = response.json()
        assert data.get('error') == 'Unauthorized'

    def test_catalog_search_unauthorized_wrong_secret(self, client):
        """
        Requesting catalog search with an invalid secret returns 401 Unauthorized.
        """
        response = client.get(
            self.SEARCH_URL,
            HTTP_X_INTERNAL_SECRET='wrong-secret-token',
        )
        assert response.status_code == 401
        data = response.json()
        assert data.get('error') == 'Unauthorized'

    def test_catalog_search_disallowed_methods(self, client):
        """
        POST, PUT, DELETE methods on /api/v1/internal/catalog/search/ return 405 Method Not Allowed.
        """
        secret = settings.INTERNAL_API_SECRET
        response_post = client.post(
            self.SEARCH_URL,
            data={'q': 'Laptop'},
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response_post.status_code == 405

        response_put = client.put(
            self.SEARCH_URL,
            data={'q': 'Laptop'},
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response_put.status_code == 405

        response_delete = client.delete(
            self.SEARCH_URL,
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response_delete.status_code == 405

    def test_catalog_search_by_text_title(self, client, catalog_setup):
        """
        Search by query string matching item title.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Strix",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 1
        assert items[0]['id'] == catalog_setup['item_laptop'].id
        assert 'Gaming Laptop ROG Strix' in items[0]['title']

    def test_catalog_search_by_text_brand(self, client, catalog_setup):
        """
        Search by query string matching brand name.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Corsair",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 1
        assert items[0]['id'] == catalog_setup['item_keyboard'].id

    def test_catalog_search_by_text_category(self, client, catalog_setup):
        """
        Search by query string matching category name.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Processors",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 1
        assert items[0]['id'] == catalog_setup['item_cpu'].id

    def test_catalog_search_by_text_description(self, client, catalog_setup):
        """
        Search by query string matching description content.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=powerhouse",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 1
        assert items[0]['id'] == catalog_setup['item_laptop'].id

    def test_catalog_search_by_text_no_matches(self, client, catalog_setup):
        """
        Search with query string that has no match returns empty items list.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=nonexistentitem12345",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data['items']) == 0
        assert data.get('total_found', 0) == 0

    def test_catalog_search_filter_by_category_id(self, client, catalog_setup):
        """
        Filter products by category ID.
        """
        secret = settings.INTERNAL_API_SECRET
        cat_id = catalog_setup['cat_peripherals'].id
        response = client.get(
            f"{self.SEARCH_URL}?category={cat_id}",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 2
        item_ids = {r['id'] for r in items}
        assert item_ids == {
            catalog_setup['item_keyboard'].id,
            catalog_setup['item_mouse'].id,
        }

    def test_catalog_search_filter_by_category_name(self, client, catalog_setup):
        """
        Filter products by category name (case-insensitive).
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?category=peripherals",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 2
        item_ids = {r['id'] for r in items}
        assert item_ids == {
            catalog_setup['item_keyboard'].id,
            catalog_setup['item_mouse'].id,
        }

    def test_catalog_search_filter_by_nonexistent_category(self, client, catalog_setup):
        """
        Filter by non-existent category returns empty results.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?category=NonExistentCategory",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 0

    def test_catalog_search_limit_parameter(self, client, catalog_setup):
        """
        Limit parameter returns only the specified number of items.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?limit=2",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data['items']) == 2
        assert data.get('limit') == 2

    def test_catalog_search_limit_invalid_string(self, client, catalog_setup):
        """
        Invalid string value for limit returns 400 Bad Request.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?limit=invalid_number",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 400
        data = response.json()
        assert data.get('error') == 'Bad Request'

    def test_catalog_search_limit_invalid_zero_and_negative(self, client, catalog_setup):
        """
        Zero or negative limit returns 400 Bad Request.
        """
        secret = settings.INTERNAL_API_SECRET
        response_zero = client.get(
            f"{self.SEARCH_URL}?limit=0",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response_zero.status_code == 400

        response_negative = client.get(
            f"{self.SEARCH_URL}?limit=-5",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response_negative.status_code == 400

    def test_catalog_search_limit_max_50(self, client, db):
        """
        Limit is capped at maximum 50 results even if a larger number is requested.
        """
        brand = Brand.objects.create(name="BulkBrand")
        category = Category.objects.create(name="BulkCat")
        bulk_items = [
            Item(
                title=f"Bulk Item {i}",
                slug=f"bulk-item-{i}",
                price=Decimal("10.00"),
                cost=Decimal("5.00"),
                stock=5,
                category=category,
                brand=brand,
                is_active=True,
            )
            for i in range(60)
        ]
        Item.objects.bulk_create(bulk_items)

        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?limit=100",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data['items']) == 50
        assert data.get('limit') == 50

    def test_catalog_search_availability_and_absolute_urls(self, client, catalog_setup):
        """
        Verify that is_available reflects stock > 0, and url returns valid absolute URLs.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            self.SEARCH_URL,
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 4

        results_by_id = {r['id']: r for r in items}

        # Item with stock=5 -> is_available=True
        laptop_data = results_by_id.get(catalog_setup['item_laptop'].id)
        assert laptop_data is not None
        assert laptop_data['is_available'] is True
        assert laptop_data['stock'] == 5
        assert laptop_data['url'].startswith('http://') or laptop_data['url'].startswith('https://')

        # Item with stock=0 -> is_available=False
        mouse_data = results_by_id.get(catalog_setup['item_mouse'].id)
        assert mouse_data is not None
        assert mouse_data['is_available'] is False
        assert mouse_data['stock'] == 0
        assert mouse_data['url'].startswith('http://') or mouse_data['url'].startswith('https://')

    def test_search_excludes_inactive_items_even_with_exact_keyword_match(self, client, catalog_setup):
        """
        Inactive items (is_active=False) must never be returned, even with an exact keyword match.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Discontinued+Legacy",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 0

        # Also verify inactive item is not present in general catalog search
        response_all = client.get(
            f"{self.SEARCH_URL}?limit=50",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        items_all = response_all.json()['items']
        assert len(items_all) == 4
        all_ids = {r['id'] for r in items_all}
        assert catalog_setup['item_inactive'].id not in all_ids

    def test_catalog_search_with_price_prefix_and_punctuation(self, client, catalog_setup):
        """
        Queries containing price prefixes and punctuation (e.g. 'Gaming Laptop ROG Strix (Precio: $1499.99)')
        are cleaned and match the expected item.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Gaming+Laptop+ROG+Strix+(Precio:+%241499.99)",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) >= 1
        assert items[0]['id'] == catalog_setup['item_laptop'].id

    def test_catalog_search_multi_token_across_fields(self, client, catalog_setup):
        """
        Disordered multi-token queries across title and brand (e.g. 'laptop strix rog asus')
        successfully match the item and rank it at the top.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=laptop+strix+rog+asus",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) >= 1
        assert items[0]['id'] == catalog_setup['item_laptop'].id
        assert items[0]['title'] == "Gaming Laptop ROG Strix"
        assert items[0]['brand'] == "Asus"

    def test_catalog_search_stop_words_filtering(self, client, catalog_setup):
        """
        Queries containing Spanish or English stop words are filtered to significant keywords.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=hola+me+interesa+el+producto+Mechanical+Keyboard+RGB",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) >= 1
        assert items[0]['id'] == catalog_setup['item_keyboard'].id

    def test_catalog_search_exact_match_priority(self, client, catalog_setup):
        """
        Exact title matches are ranked higher than newer items whose description
        contains the search tokens.
        """
        # Created after item_keyboard so it has a higher ID; if ranking broke and
        # fell back to -id ordering, this item would erroneously rank first.
        desc_match_item = Item.objects.create(
            title="USB Desk Hub",
            description="Compatible with Mechanical Keyboard RGB setups",
            price=Decimal("45.00"),
            cost=Decimal("20.00"),
            stock=10,
            category=catalog_setup['cat_peripherals'],
            brand=catalog_setup['brand_logitech'],
            supplier=catalog_setup['supplier'],
            is_active=True,
        )

        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Mechanical+Keyboard+RGB",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 2
        assert items[0]['id'] == catalog_setup['item_keyboard'].id
        assert items[1]['id'] == desc_match_item.id

    def test_search_with_brand_and_category_combination(self, client, catalog_setup):
        """
        Search combining brand and category names: 'Intel Processors Desktop'
        must match Core i9 processor item.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=Intel+Processors+Desktop",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) >= 1
        assert items[0]['id'] == catalog_setup['item_cpu'].id
        assert items[0]['brand'] == "Intel"
        assert items[0]['category'] == "Processors"

    def test_search_partial_keywords_case_insensitive(self, client, catalog_setup):
        """
        Search with uppercase and lowercase variations: 'KEYBOARD rgb CORSAIR'
        must match Corsair Mechanical Keyboard.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=KEYBOARD+rgb+CORSAIR",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) >= 1
        assert items[0]['id'] == catalog_setup['item_keyboard'].id
        assert items[0]['brand'] == "Corsair"

    def test_search_structured_payload_fields(self, client, catalog_setup):
        """
        Verify that all mandatory fields are present in the response schema.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=ROG+Strix",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        data = response.json()
        assert 'total_found' in data
        assert 'limit' in data
        assert 'items' in data

        item = data['items'][0]
        for field in ['id', 'title', 'description', 'price', 'stock', 'is_available', 'category', 'brand', 'url']:
            assert field in item, f"Missing expected field '{field}' in search item payload"

    def test_search_empty_query_returns_latest_active_items(self, client, catalog_setup):
        """
        Query with whitespace only returns active catalog items up to limit.
        """
        secret = settings.INTERNAL_API_SECRET
        response = client.get(
            f"{self.SEARCH_URL}?q=+++",
            HTTP_X_INTERNAL_SECRET=secret,
        )
        assert response.status_code == 200
        items = response.json()['items']
        assert len(items) == 4
        matched_ids = [item['id'] for item in items]
        assert catalog_setup['item_inactive'].id not in matched_ids


@pytest.mark.django_db
class TestCategorySynonymAndIntentMapping:
    """
    Validates English/Spanish synonym mappings and price intent modifiers.
    Specifically tests queries like 'dime un libro barato' -> mapped to 'Books' category with budget sorting.
    """

    def test_synonym_normalization_and_category_detection(self):
        cleaned, tokens = normalize_and_tokenize_query("dime un libro barato")
        category, price_intent = detect_category_synonym_and_price_intent("dime un libro barato")
        assert category == "Books"
        assert price_intent == "asc"
        assert "libro" in cleaned
        assert "libro" in tokens

    def test_search_catalog_with_libro_barato_query(self, db):
        cat_books = Category.objects.create(name="Books")
        cat_tech = Category.objects.create(name="Electronics")
        brand = Brand.objects.create(name="Penguin")
        supplier = Supplier.objects.create(name="BookDistributor", country="UK")

        book_cheap = Item.objects.create(
            title="Clean Code: A Handbook of Agile Software Craftsmanship",
            description="Classic programming book on writing clean software",
            price=Decimal("19.99"),
            cost=Decimal("10.00"),
            stock=10,
            category=cat_books,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )
        book_expensive = Item.objects.create(
            title="The Art of Computer Programming (Collector Edition)",
            description="Comprehensive multi-volume algorithms reference book",
            price=Decimal("199.99"),
            cost=Decimal("120.00"),
            stock=5,
            category=cat_books,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )
        tech_item = Item.objects.create(
            title="Wireless Mouse",
            description="Optical mouse with USB receiver",
            price=Decimal("15.00"),
            cost=Decimal("8.00"),
            stock=20,
            category=cat_tech,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )

        res = search_catalog_service("dime un libro barato")
        assert res["total_found"] == 2
        assert res["mapped_category"] == "Books"
        assert res["price_intent"] == "asc"

        returned_ids = {item["id"] for item in res["items"]}
        assert returned_ids == {book_cheap.id, book_expensive.id}
        assert tech_item.id not in returned_ids

        # The cheap book should be ranked first due to budget intent
        first_item = res["items"][0]
        assert first_item["id"] == book_cheap.id
        assert first_item["price"] == 19.99

    def test_search_catalog_with_spanish_synonyms(self, db):
        cat_phones = Category.objects.create(name="Cell_Phones_and_Accessories")
        cat_games = Category.objects.create(name="Video_Games")
        brand = Brand.objects.create(name="Sony")
        supplier = Supplier.objects.create(name="SupplierA", country="Japan")

        phone = Item.objects.create(
            title="Galaxy Ultra 5G",
            description="Smartphone with AMOLED display",
            price=Decimal("899.00"),
            cost=Decimal("600.00"),
            stock=8,
            category=cat_phones,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )
        game = Item.objects.create(
            title="Elden Ring",
            description="Fantasy action RPG game",
            price=Decimal("59.99"),
            cost=Decimal("30.00"),
            stock=15,
            category=cat_games,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )

        res_celular = search_catalog_service("quiero comprar un celular")
        assert res_celular["mapped_category"] == "Cell_Phones_and_Accessories"
        assert any(item["id"] == phone.id for item in res_celular["items"])

        res_juego = search_catalog_service("recomiéndame un videojuego")
        assert res_juego["mapped_category"] == "Video_Games"
        assert any(item["id"] == game.id for item in res_juego["items"])
