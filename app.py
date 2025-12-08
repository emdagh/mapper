import argparse
import requests
import xml.etree.ElementTree as ET
import os
import sys
import zipfile
import subprocess # NEW: For running external commands like ogr2ogr
import shutil
from urllib.parse import urlparse

# --- Configuration ---
FEED_URL = "https://nedlasting.geonorge.no/geonorge/ATOM-feeds/N50Kartdata_AtomFeedGML.xml"
PARCEL_FEED_URL = 'http://nedlasting.geonorge.no/geonorge/ATOM-feeds/MatrikkelenEiendomskartTeig_AtomFeedGML.xml'
ADDRESS_FEED_URL ='http://nedlasting.geonorge.no/geonorge/ATOM-feeds/MatrikkelenAdresse_AtomFeedGML.xml'

ALL_FEEDS = [FEED_URL, PARCEL_FEED_URL, ADDRESS_FEED_URL]

DOWNLOAD_DIR = "./geonorge_downloads"
UNZIP_DIR = "./geonorge_unzipped" # Directory for extracted files (GML)
GPKG_OUTPUT = "N50_Kartdata_Merged.gpkg" # NEW: Output file for the merged GeoPackage
OSM_OUTPUT = "N50_Kartdata_Export.osm" # NEW: Output file for the OSM data
TRANSLATION_FILE = "translation.py" # NEW: Translation file for ogr2osm

# Define the XML Namespace for the Atom feed
ATOM_NS = "http://www.w3.org/2005/Atom"
# Helper to format tags with the Atom namespace
TAG = lambda t: f'{{{ATOM_NS}}}{t}'

def parse_feed(xml_content, target_communes, target_etrs_codes):
    """
    Parses the Atom feed XML content and filters entries based on target communes and ETRS codes.
    
    Args:
        xml_content (str): The raw XML content of the Atom feed.
        target_communes (set): A set of commune names to filter by (or empty set for all).
        target_etrs_codes (set): A set of ETRS/EPSG codes (e.g., '25832') to filter by.
        
    Returns:
        list: A list of dicts, each containing 'commune' and 'url'.
    """
    
    download_links = []
    
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as e:
        print(f"Error parsing XML content: {e}", file=sys.stderr)
        return []

    # Iterate over all <entry> elements
    for entry in root.findall(TAG('entry')):
        commune_name = None
        download_url = None
        etrs_code = None

        # 1. Find the commune name and ETRS code from the <category> elements
        for category in entry.findall(TAG('category')):
            
            # Extract Commune name
            if category.attrib.get('term') == 'Kommune':
                commune_name = category.attrib.get('label')
            
            # Extract ETRS/EPSG code from the CRS category
            if category.attrib.get('scheme') == 'http://www.opengis.net/def/crs/':
                term = category.attrib.get('term', '')
                if term.startswith('EPSG:'):
                    etrs_code = term.split(':')[1] # e.g., extracts '25832' from 'EPSG:25832'

        # 2. Find the download URL from the <link> element
        for link in entry.findall(TAG('link')):
            if link.attrib.get('rel') == 'alternate':
                download_url = link.attrib.get('href')
                break

        # 3. Apply filters
        # Check if all required fields are present and meet the filtering criteria
        if commune_name and download_url and etrs_code:
            
            # Filter 1: Commune check (True if target_communes is empty or name is in set)
            commune_match = not target_communes or commune_name in target_communes
            
            # Filter 2: ETRS check (True if code is in the target set)
            etrs_match = etrs_code in target_etrs_codes
            
            if commune_match and etrs_match:
                download_links.append({
                    'commune': commune_name,
                    'url': download_url,
                    'etrs': etrs_code # Include ETRS in the dict for reference
                })
        
    return download_links

def download_files(links):
    """
    Downloads the files for the given list of links.
    
    Args:
        links (list): A list of dicts containing 'commune' and 'url'.
        
    Returns:
        list: A list of file paths for the successfully downloaded files.
    """
    
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    print(f"Target download directory: {DOWNLOAD_DIR}")
    print("-" * 35)

    download_count = 0
    downloaded_paths = []
    
    for item in links:
        commune = item['commune']
        url = item['url']
        
        # Extract filename from the URL
        filename = os.path.basename(urlparse(url).path)
        dest_path = os.path.join(DOWNLOAD_DIR, filename)

        print(f"-> Downloading '{commune}' data to {dest_path}")

        try:
            # Use stream=True for large files
            with requests.get(url, stream=True, allow_redirects=True) as r:
                r.raise_for_status() # Raise HTTPError for bad responses (4xx or 5xx)
                
                # Write content to file chunk by chunk
                with open(dest_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        f.write(chunk)
            
            print(f"   [SUCCESS] Downloaded: {filename}")
            download_count += 1
            downloaded_paths.append(dest_path)
            
        except requests.exceptions.RequestException as e:
            print(f"   [FAILURE] Could not download file from {url}. Error: {e}", file=sys.stderr)

    print("-" * 35)
    print(f"Total files downloaded: {download_count}")
    return downloaded_paths

def unzip_files(zip_paths):
    """
    Unzips a list of files into the UNZIP_DIR.
    
    Args:
        zip_paths (list): A list of paths to the downloaded ZIP files.
        
    Returns:
        int: The count of successfully unzipped files.
    """
    if not zip_paths:
        return 0

    print("\n--- Starting Unzip Process ---")
    os.makedirs(UNZIP_DIR, exist_ok=True)
    print(f"Target unzip directory: {UNZIP_DIR}")
    print("-" * 35)

    unzipped_count = 0

    for zip_path in zip_paths:
        try:
            print(f"-> Unzipping {os.path.basename(zip_path)}...")
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                # Extract all contents to the specified directory
                zip_ref.extractall(UNZIP_DIR)
            
            print(f"   [SUCCESS] Extracted contents to {UNZIP_DIR}")
            unzipped_count += 1
        
        except zipfile.BadZipFile:
            print(f"   [ERROR] File is not a valid zip file: {zip_path}", file=sys.stderr)
        except Exception as e:
            print(f"   [ERROR] Failed to unzip {os.path.basename(zip_path)}. Error: {e}", file=sys.stderr)

    print("-" * 35)
    print(f"Total files successfully unzipped: {unzipped_count}")
    return unzipped_count

def merge_gml_to_gpkg(unzip_dir, output_gpkg):
    """
    Merges all GML files found in unzip_dir into a single GeoPackage file using ogr2ogr.
    
    Args:
        unzip_dir (str): Directory containing the extracted GML files.
        output_gpkg (str): The name of the output GeoPackage file.
        
    Returns:
        bool: True if merging was successful, False otherwise.
    """
    # Find all GML files in the unzip directory
    gml_files = [os.path.join(unzip_dir, f) for f in os.listdir(unzip_dir) if f.lower().endswith('.gml')]
    
    if not gml_files:
        print("\nNo GML files found for merging. Skipping ogr2ogr step.")
        return False

    # Check for ogr2ogr availability (requires GDAL/OGR installation)
    try:
        subprocess.run(['ogr2ogr', '--version'], check=True, capture_output=True)
    except FileNotFoundError:
        print("\n[ERROR] The 'ogr2ogr' command was not found.", file=sys.stderr)
        print("Please ensure GDAL/OGR is installed and available in your system's PATH.", file=sys.stderr)
        return False

    print("\n--- Starting GML to GeoPackage Merge (using ogr2ogr) ---")
    print(f"Output GPKG file: {output_gpkg}")
    print(f"Found {len(gml_files)} GML files to merge.")
    print("-" * 55)

    success = True
    
    # 1. Process the first GML file to CREATE the GPKG file
    first_gml = gml_files[0]
    print(f"Creating {output_gpkg} with: {os.path.basename(first_gml)}")

    #dir, name = os.path.split(first_gml)
    #output_gpkg = os.path.splitext(os.path.basename(first_gml))[0] + ".gpkg"
    # Command: ogr2ogr -f GPKG <output.gpkg> <first_file.gml>
    command_create = ['ogr2ogr', '-f', 'GPKG', output_gpkg, first_gml]
    
    try:
        # Check=True raises an error for non-zero exit codes
        subprocess.run(command_create, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Failed to create GPKG with first file: {os.path.basename(first_gml)}", file=sys.stderr)
        print(f"Stdout: {e.stdout}", file=sys.stderr)
        print(f"Stderr: {e.stderr}", file=sys.stderr)
        return False
    except Exception as e:
        print(f"[CRITICAL ERROR] Failed during subprocess execution: {e}", file=sys.stderr)
        return False

    # 2. Process remaining GML files, appending to the existing GPKG
    for gml_file in gml_files[1:]:
        print(f"Appending data from: {os.path.basename(gml_file)}")
        # Command: ogr2ogr -update -append <output.gpkg> <next_file.gml>
        # -update: Opens the output file in update mode
        # -append: Appends new data to existing layers instead of overwriting
        command_append = ['ogr2ogr', '-update', '-append', output_gpkg, gml_file]
        
        try:
            subprocess.run(command_append, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            # We treat append errors as warnings and continue, but mark the overall process as unsuccessful
            print(f"[WARNING] Failed to append file: {os.path.basename(gml_file)}. Data may be incomplete.", file=sys.stderr)
            success = False

    if success:
        print("-" * 55)
        print(f"Successfully merged all available GML data into {output_gpkg}")
    else:
        print("-" * 55)
        print(f"Finished merge process with some warnings/errors. Check {output_gpkg} for completeness.")

    return success
def convert_gpkg_to_osm(input_gpkg, output_osm, translation_file):
    """
    Converts a GeoPackage file to an OSM file using ogr2osm.
    
    Args:
        input_gpkg (str): The name of the input GeoPackage file.
        output_osm (str): The name of the output OSM file.
        translation_file (str): The translation script for ogr2osm.
        
    Returns:
        bool: True if conversion was successful, False otherwise.
    """
    if not os.path.exists(input_gpkg):
        print(f"\n[ERROR] Input GPKG file not found: {input_gpkg}. Skipping ogr2osm step.", file=sys.stderr)
        return False

    # Check for ogr2osm availability
    try:
        subprocess.run(['ogr2osm', '--help'], check=True, capture_output=True)
    except FileNotFoundError:
        print("\n[ERROR] The 'ogr2osm' command was not found.", file=sys.stderr)
        print("Please ensure ogr2osm is installed and available in your system's PATH.", file=sys.stderr)
        return False

    print("\n--- Starting GeoPackage to OSM Conversion (using ogr2osm) ---")
    print(f"Input GPKG: {input_gpkg}")
    print(f"Translation File: {translation_file}")
    print(f"Output OSM file: {output_osm}")
    print("-" * 55)

    # Command: ogr2osm --translation <translation.py> <input.gpkg> -o <output.osm>
    command = [
        'ogr2osm',
        '-t', translation_file,
        '-o', output_osm,
        input_gpkg,
        #'--positive-coords' # Recommended for GeoPackages/ETRS coordinates
    ]
    
    try:
        # Execute the ogr2osm command
        result = subprocess.run(command, check=True, capture_output=True, text=True, encoding='utf-8')
        print(f"[SUCCESS] OSM file created: {output_osm}")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] Failed to convert GPKG to OSM using ogr2osm.", file=sys.stderr)
        print(f"Command failed with exit code {e.returncode}.", file=sys.stderr)
        print(f"Stderr: {e.stderr}", file=sys.stderr)
        return False
    except Exception as e:
        print(f"[CRITICAL ERROR] Failed during ogr2osm subprocess execution: {e}", file=sys.stderr)
        return False



def main():
    """Main function to run the downloader."""
    parser = argparse.ArgumentParser(
        description="Downloads, unzips, and merges GML files from the Geonorge N50 Kartdata Atom Feed into a single GeoPackage (GPKG).",
        epilog="If no communes are specified, all available files will be downloaded."
    )
    parser.add_argument(
        'communes', 
        nargs='*', # 0 or more arguments
        default=[], 
        help='List of commune names (e.g., "Oslo" "Bergen"). Case sensitive.'
    )
    parser.add_argument(
        '--etrs',
        nargs='*', # 0 or more arguments
        default=['25832', '25833'],
        help='List of ETRS/EPSG codes to filter by (e.g., "25832" or "25833"). Defaults to both.'
    )
    
    args = parser.parse_args()
    target_communes = set(args.communes)
    target_etrs_codes = set(args.etrs)

    print("--- Geonorge N50 Kartdata Downloader, Extractor & Merger ---")
    if not target_communes:
        print("Mode: Downloading ALL communes.")
    else:
        print(f"Mode: Downloading entries for communes: {', '.join(target_communes)}")
    
    print(f"Filtering by ETRS/EPSG codes: {', '.join(target_etrs_codes)}")
    print("-" * 35)
    downloaded_zip_paths = []
    for feed in ALL_FEEDS:
        # 1. Fetch the feed
        print(f"Fetching feed from {feed}...")
        try:
            response = requests.get(feed, allow_redirects=True)
            response.raise_for_status() # Check for bad status codes
            feed_content = response.text
        except requests.exceptions.RequestException as e:
            print(f"Error fetching feed: {e}", file=sys.stderr)
            sys.exit(1)

        # 2. Parse and filter links
        print("Parsing feed and extracting download links...")
        links_to_download = parse_feed(feed_content, target_communes, target_etrs_codes)
    
        if not links_to_download:
            print(f"No matching entries found in the feed. ({target_communes})")
            return

        print(f"Found {len(links_to_download)} files to download.")

        # 3. Download the files
        downloaded_zip_paths.extend(download_files(links_to_download))

    # 4. Unzip the files
    if downloaded_zip_paths:
        unzip_files(downloaded_zip_paths)
        
        # 5. Merge the GML files using ogr2ogr
        #os.makedirs(GPKG_OUTPUT, exist_ok=True)
        merge_success = merge_gml_to_gpkg(UNZIP_DIR, GPKG_OUTPUT)
        # 6. Convert the merged GPKG to OSM using ogr2osm
        #os.remove(OSM_OUTPUT)
        if merge_success:
            convert_gpkg_to_osm(GPKG_OUTPUT, OSM_OUTPUT, TRANSLATION_FILE)
        print('--- Converting OSM -> PBF');
        try:
            subprocess.run(['osmium', 'cat', OSM_OUTPUT, '-o', OSM_OUTPUT + '.pbf', '--overwrite'], check=True, capture_output=True)
        except FileNotFoundError:
            pass
        return False

        shutil.rmtree(DOWNLOAD_DIR, ignore_errors=True)
        shutil.rmtree(UNZIP_DIR, ignore_errors=True)

    else:
        print("\nNo files were successfully downloaded, skipping unzip and merge steps.")


if __name__ == "__main__":
    main()