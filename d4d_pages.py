
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from pathlib import Path
from PIL import Image
import csv
import re

# =========================================================
# CONFIG
# =========================================================

SCRIPT_DIR = Path(__file__).resolve().parent

BASE_DIR = SCRIPT_DIR / "Paris_Hypermarket_Flyer"
PAGES_DIR = BASE_DIR / "flyer_pages"
CROPS_DIR = BASE_DIR / "product_tiles"
CONTACT_DIR = BASE_DIR / "contact_sheets"

FLYER_URL = (
    "https://d4donline.com/en/qatar/doha/offers/"
    "paris-hypermarket-950/803802/"
    "doha-qatar-paris-hypermarket-offers-super-saver-al-attiyah"
)

# Grid settings - adjustable after reviewing previews
ROWS = 4
COLS = 3

# Flyer page margins
TOP_MARGIN = 0.08
BOTTOM_MARGIN = 0.04
LEFT_MARGIN = 0.02
RIGHT_MARGIN = 0.02

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/130 Safari/537.36"
    )
}

# Fallback URLs for the 5 pages previously identified
FALLBACK_PAGES = {
    1: "https://cdn.d4donline.com/u/d/26/11/17/7eb9c9e8e1182efbfc85e157cc06cb68.webp",
    2: "https://cdn.d4donline.com/u/d/26/11/17/dc3ca22bed762b9b72a9967fd4fed0d8.webp",
    3: "https://cdn.d4donline.com/u/d/26/11/17/5549e83c99e79f2bf24a5bb93b3c4fdf.webp",
    4: "https://cdn.d4donline.com/u/d/26/11/17/e20a64f18652f3abb677fb0004d106c9.webp",
    5: "https://cdn.d4donline.com/u/d/26/11/17/6e637a24bffce67d2496c284a41e1be8.webp",
}


# =========================================================
# DOWNLOAD FLYER PAGE URLS
# =========================================================

def extract_image_url(element):
    for source in element.find_all("source"):
        for attr in ("srcset", "data-srcset", "src", "data-src"):
            value = source.get(attr)
            if value:
                return value.split(",")[0].strip().split()[0]

    img = element.find("img")

    if img:
        for attr in (
            "src", "data-src", "data-original",
            "data-lazy-src", "srcset", "data-srcset"
        ):
            value = img.get(attr)
            if value:
                return value.split(",")[0].strip().split()[0]

    return None


def get_page_urls():

    print("Checking D4D webpage...")

    pages = {}

    try:
        response = requests.get(
            FLYER_URL,
            headers=HEADERS,
            timeout=30
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for element in soup.select("picture.offer-page"):

            number = (
                element.get("data-page-no")
                or element.get("data-index")
            )

            image_url = extract_image_url(element)

            if number and image_url:
                try:
                    number = int(number)
                    pages[number] = urljoin(
                        FLYER_URL, image_url
                    )
                except ValueError:
                    pass

        print("Pages found on webpage:", len(pages))

    except Exception as e:
        print("Webpage extraction issue:", e)

    # Fill missing pages with known fallback URLs
    for number, url in FALLBACK_PAGES.items():
        if number not in pages:
            pages[number] = url

    return pages


# =========================================================
# DOWNLOAD IMAGE FILES
# =========================================================

def download_pages(page_urls):

    PAGES_DIR.mkdir(parents=True, exist_ok=True)

    downloaded_files = []

    for number, url in sorted(page_urls.items()):

        destination = PAGES_DIR / f"page_{number:02d}.webp"

        try:
            print(f"Downloading flyer page {number}...")

            response = requests.get(
                url,
                headers=HEADERS,
                timeout=60
            )
            response.raise_for_status()

            # Validate that it is an actual image
            image = Image.open(
                __import__("io").BytesIO(response.content)
            )
            image.verify()

            destination.write_bytes(response.content)

            downloaded_files.append(destination)

            print(f"Saved: {destination.name}")

        except Exception as e:
            print(f"FAILED page {number}: {e}")

    return downloaded_files


# =========================================================
# CROP PRODUCT TILES
# =========================================================

def crop_page(image_path, page_number):

    image = Image.open(image_path).convert("RGB")

    width, height = image.size

    x_start = int(width * LEFT_MARGIN)
    x_end = int(width * (1 - RIGHT_MARGIN))

    y_start = int(height * TOP_MARGIN)
    y_end = int(height * (1 - BOTTOM_MARGIN))

    usable_width = x_end - x_start
    usable_height = y_end - y_start

    output_folder = CROPS_DIR / f"page_{page_number:02d}"
    output_folder.mkdir(parents=True, exist_ok=True)

    crop_files = []

    for row in range(ROWS):
        for col in range(COLS):

            x1 = x_start + int(col * usable_width / COLS)
            x2 = x_start + int((col + 1) * usable_width / COLS)

            y1 = y_start + int(row * usable_height / ROWS)
            y2 = y_start + int((row + 1) * usable_height / ROWS)

            tile = image.crop((x1, y1, x2, y2))

            tile_number = row * COLS + col + 1

            filename = (
                f"page_{page_number:02d}_"
                f"tile_{tile_number:02d}.jpg"
            )

            output_path = output_folder / filename

            tile.save(output_path, quality=95)

            crop_files.append(output_path)

    return crop_files


# =========================================================
# CONTACT SHEET
# =========================================================

def create_contact_sheet(image_paths, output_path):

    if not image_paths:
        return

    thumb_width = 300
    thumb_height = 220

    columns = 3
    rows = (len(image_paths) + columns - 1) // columns

    sheet = Image.new(
        "RGB",
        (columns * thumb_width, rows * thumb_height),
        "white"
    )

    for index, path in enumerate(image_paths):

        image = Image.open(path).convert("RGB")
        image.thumbnail((thumb_width - 10, thumb_height - 10))

        canvas = Image.new(
            "RGB",
            (thumb_width, thumb_height),
            "white"
        )

        x = (thumb_width - image.width) // 2
        y = (thumb_height - image.height) // 2

        canvas.paste(image, (x, y))

        sheet_x = (index % columns) * thumb_width
        sheet_y = (index // columns) * thumb_height

        sheet.paste(canvas, (sheet_x, sheet_y))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=90)

    print("Preview created:", output_path.name)


# =========================================================
# CREATE CSV INDEX
# =========================================================

def create_csv(all_tiles):

    csv_path = BASE_DIR / "product_index.csv"

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "page",
                "tile",
                "image_path",
                "product_name",
                "price",
                "offer"
            ]
        )

        writer.writeheader()

        for page_number, tiles in all_tiles.items():

            for tile in tiles:

                writer.writerow({
                    "page": page_number,
                    "tile": tile.name,
                    "image_path": str(tile.resolve()),
                    "product_name": "",
                    "price": "",
                    "offer": ""
                })

    print("CSV created:", csv_path)


# =========================================================
# MAIN
# =========================================================

def main():

    BASE_DIR.mkdir(parents=True, exist_ok=True)
    CROPS_DIR.mkdir(parents=True, exist_ok=True)
    CONTACT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 50)
    print("D4D FLYER DOWNLOADER + PRODUCT CROPPER")
    print("=" * 50)

    # Step 1: Get page URLs
    page_urls = get_page_urls()

    print("Total page URLs:", len(page_urls))

    # Save URLs
    with (BASE_DIR / "flyer_urls.txt").open(
        "w", encoding="utf-8"
    ) as file:

        for number, url in sorted(page_urls.items()):
            file.write(f"Page {number}: {url}\n")

    # Step 2: Download pages
    downloaded = download_pages(page_urls)

    if not downloaded:
        print("ERROR: No flyer pages were downloaded.")
        return

    # Step 3: Crop product tiles
    all_tiles = {}

    for image_path in downloaded:

        match = re.search(r"page_(\d+)", image_path.name)
        page_number = int(match.group(1))

        print(f"\nCropping page {page_number}...")

        tiles = crop_page(image_path, page_number)

        all_tiles[page_number] = tiles

        # Step 4: Preview
        create_contact_sheet(
            tiles,
            CONTACT_DIR / f"page_{page_number:02d}_preview.jpg"
        )

    # Step 5: CSV
    create_csv(all_tiles)

    total_tiles = sum(
        len(tiles) for tiles in all_tiles.values()
    )

    print("\n" + "=" * 50)
    print("ALL DONE!")
    print("Pages downloaded:", len(downloaded))
    print("Product tiles created:", total_tiles)
    print("Output directory:", BASE_DIR)
    print("=" * 50)


if __name__ == "__main__":
    main()
