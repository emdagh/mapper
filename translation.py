import ogr2osm
from osgeo import ogr

class N50Translation(ogr2osm.TranslationBase):
    def __init__(self):
        super().__init__()
        
        # Mapping N50 'objtype' to OSM primary tags
        self.land_cover_mapping = {
            'DyrketMark': {'landuse': 'farmland'},
            'Skog': {'natural': 'wood'},  # Or landuse=forest depending on preference
            'Myr': {'natural': 'wetland', 'wetland': 'bog'},
            'Isbre': {'natural': 'glacier'},
            'Snøisbre': {'natural': 'glacier'},
            'ÅpentOmråde': {'natural': 'heath'}, # Often heath or bare rock in N50
            'Innsjø': {'natural': 'water', 'water': 'lake'},
            'Innsjøkant': {'natural': 'water', 'water': 'lake'}, # For boundary lines
            'ElvBekk': {'waterway': 'stream'},
            'Elv': {'waterway': 'river'},
            'Havflate': {'natural': 'water', 'water': 'ocean'}, # Usually not imported, but defined just in case
            'Industriområde': {'landuse': 'industrial'},
            'BymessigBebyggelse': {'landuse': 'residential'},
            'Tettbebyggelse': {'landuse': 'residential'},
            'Gravplass': {'amenity': 'graveyard', 'landuse': 'cemetery'},
            'Park': {'leisure': 'park'},
            'SportIdrettsplass': {'leisure': 'sports_centre'},
            'Lufthavn': {'aeroway': 'aerodrome'},
            'Rullebane': {'aeroway': 'runway'},
            'Teig' : { 'landuse': 'parcel' }
        }

        # Mapping road categories (vegkategori)
        self.road_mapping = {
            # E: Europaveg 
            'E': 'motorway',         
            # R: Riksveg 
            'R': 'primary',       
            # F: Fylkesveg 
            'F': 'secondary',   
            # K: Kommunal veg 
            'K': 'residential',     
            # P: Privat veg (Service roads are often private in rural areas)
            'P': 'service',        
            # S: Skogsveg (Logging/Forest Road)
            'S': 'track',          
            # G: Gang- og sykkelveg 
            'G': 'path',    
        }

    def filter_road(self, tags):
        new_tags = {}
        
        vegkat = tags.get('vegkategori')
        motorveg = tags.get('motorvegtype')
        typeveg = tags.get('typeVeg')
        
        # Default to road (fallback if category is missing/unknown)
        osm_highway = self.road_mapping.get(vegkat, 'road')
        #osm_highway = 'road'

        vegnummer_value = tags.get('vegnummer')
        if vegnummer_value:
            new_tags['ref'] = vegnummer_value

        
        if vegkat in self.road_mapping:
            
            # Special handling for Private roads
            if vegkat == 'P':
                new_tags['access'] = 'private'
            elif vegkat == 'S':
                # Skogsveg (Logging/Forest Road)
                new_tags['tracktype'] = 'grade3' # Default medium quality
                new_tags['motor_vehicle'] = 'forestry'
            elif vegkat == 'G':
            # Gang- og sykkelveg (Combined Path)
                new_tags['foot'] = 'yes'
                new_tags['bicycle'] = 'yes'
                new_tags['segregated'] = 'no' # Assume combined use
        
        # Upgrade Europavei/Riksvei if strictly marked as Motorway in attributes
        #if motorveg == 'Motorveg':
        #    osm_highway = 'motorway'
        #elif motorveg == 'Motortrafikkveg':
        #    osm_highway = 'trunk'

        new_tags['highway'] = osm_highway

        return new_tags

    def filter_tags(self, tags):
        if not tags:
            return
        print(tags) 

        # New tags dictionary
        new_tags = {}


        objtype = tags.get('__LAYER', 'undefined').strip()
        new_tags['object_type'] = objtype
        
        if len(objtype) == 0:
            return
        # --- 2. OBJECT TYPE MAPPING ---
        
        # -> ROADS (VegSenterlinje)
        if objtype in ['VegSenterlinje', 'Veglenke']:
            new_tags = self.filter_road(tags)

        elif objtype in ['Vegadresse']:
        #    new_tags['id'] = tags.get('teiggrenseId') #: '270038597'
        #    new_tags['boundary'] = 'parcel'
        #    new_tags['name'] = tags.get('bruksnavn')
        #    new_tags['parcel_id'] = tags.get('gardsnummer') + '/' + tags.get('bruksnummer')
            new_tags['addr:street'] = tags.get('adressenavn')
            new_tags['addr:housenumber'] = tags.get('nummer')
        elif objtype in ['Matrikkeladresse']:
            new_tags['addr:plot'] = tags.get('adresseTekst')
        elif objtype in ['Eiendomsgrense']:
            new_tags['boundary'] = 'parcel'
        # -> BUILDINGS (Bygning)
        elif objtype == 'Bygning':
            new_tags['building'] = 'yes'
            
            # Attempt to map specific building types if 'bygningstype' exists
            # N50 codes are integers (NS 3420). 
            # This is a simplified subset; N50 often generalizes buildings.
            b_type = tags.get('bygningstype')
            if b_type:
                try:
                    code = int(b_type)
                    if 111 <= code <= 113: new_tags['building'] = 'house' # Enebolig
                    elif 121 <= code <= 124: new_tags['building'] = 'apartments' # Bygård/blokk
                    elif 130 <= code <= 146: new_tags['building'] = 'residential' # Annet bolig
                    elif 161 <= code <= 163: new_tags['building'] = 'cabin' # Hytte
                    elif 210 <= code <= 299: new_tags['building'] = 'industrial'
                    elif 310 <= code <= 399: new_tags['building'] = 'office'
                    elif 610 <= code <= 699: new_tags['building'] = 'church' # Or generic religious
                except ValueError:
                    pass

        # -> LAND COVER & NATURE (Using the mapping dict)
        elif objtype in self.land_cover_mapping:
            mapping = self.land_cover_mapping[objtype]
            new_tags.update(mapping)

        # -> POWER LINES
        elif objtype == 'Ledning': # Often power lines in N50
            new_tags['power'] = 'line'
        
        # -> ADMINISTRATIVE BOUNDARIES (If present)
        elif objtype in ['Kommune', 'Fylke', 'Riksgrense']:
            new_tags['boundary'] = 'administrative'
            if objtype == 'Riksgrense': new_tags['admin_level'] = '2'
            if objtype == 'Fylke': new_tags['admin_level'] = '4'
            if objtype == 'Kommune': new_tags['admin_level'] = '7'

        # --- 3. METADATA RETENTION ---
        # Keep source names if useful for import review
        new_tags['source'] = 'Kartverket N50'
        
        # Copy 'navn' (Name) if it exists
        if 'streng' in tags:
            new_tags['name'] = tags['streng']
            
        # Keep elevation info for contour lines or height points
        if 'høyde' in tags:
            elevation_field     = tags['høyde']
            new_tags['contour'] = 'elevation'
            new_tags['ele']     = elevation_field
            try:
                height = float(elevation_field)
                
                # 3. Apply logic to distinguish major/minor contours (for mkgmap styling)
                if height % 100 == 0:
                    # Major (Index) Contours - every 100m
                    new_tags['contour_ext'] = 'elevation_major'
                elif height % 20 == 0:
                    # Minor Contours - every 20m
                    new_tags['contour_ext'] = 'elevation_medium'

            except ValueError:
                # Handle cases where elevation_field is not a valid number
                pass
        print(new_tags)
        return new_tags
    
    def filter_layer(self, layer):
        if not layer:
            return
        
        layername = layer.GetName()
        
        blacklist = ['FiktivDelelinje', 'Hjelpelinje', 'Teiggrensepunkt']
        #whitelist = ['Teig'] #'Bygning', 'Skog']

        if layername in blacklist:
            return None

        print(layername)
        
        # Add a __LAYER field
        field = ogr.FieldDefn('__LAYER', ogr.OFTString)
        field.SetWidth(len(layername))
        layer.CreateField(field)

        # Set the __LAYER field to the name of the current layer
        for j in range(layer.GetFeatureCount()):
            ogrfeature = layer.GetNextFeature()
            ogrfeature.SetField('__LAYER', layername)
            layer.SetFeature(ogrfeature)
        
        # Reset the layer's read position so features are read later on
        layer.ResetReading()
        
        return layer

    def filter_feature(self, ogrfeature, layer_fields, reproject):
        if not ogrfeature:
            return


        # --- Nytt filter: Fjern FiktivDelelinje som forespurt ---
        #index = ogrfeature.GetFieldIndex('STATUS')
        #if index >= 0:
        #    if ogrfeature.GetField(index) in ('History', 'For Construction', 'Proposed'):
        #        return None
        return ogrfeature
