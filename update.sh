#!/bin/bash

set -ex

rm -f *.osm
#python3 -m app "Grimstad" --etrs 25832
ogr2osm -t ./translation.py -o N50_Kartdata_Export.osm ./N50_Kartdata_Merged.gpkg  > log.txt
osmium cat N50_Kartdata_Export.osm -o N50_Kartdata_Export.osm.pbf  --overwrite
rm -rf ./gmapi/ 
java -jar -ea /bin/mkgmap.jar \
    --style-file=$(pwd)/mkgmap-style-sheets/styles/generic\ new  \
    --family-id=2000 \
    --series-name=Grimstad_N50 \
    --area-name=Grimstad \
    --verbose \
    --gmapi \
    --route \
    --add-pois-to-areas \
    --add-pois-to-lines \
    --link-pois-to-ways \
    --tdbfile \
    --housenumbers \
    --road-name-pois=0x640a \
    --draw-priority=25 \
    --output-dir=gmapi \
    ./N50_Kartdata_Export.osm.pbf \
    $(pwd)/mkgmap-style-sheets/typ/osm\ generic\ new/2000.TYP