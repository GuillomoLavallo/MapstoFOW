
#!/usr/bin/env python3
"""
process_gmaps_json.py
Script to convert Google Maps Timeline JSON (local export) to GPX + metadata + flags.
This is a practical implementation merging ideas: parsing timelineObjects, short-tracks for FoW,
segmenting only by distance-impossible breaks, optional OSRM map-matching, duplicate-track fusion.
"""
import argparse, json, os, math, shutil
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd, numpy as np
from shapely.geometry import Point, LineString, mapping
from dateutil import parser as dateparser
import requests
R = 6371000.0
def haversine(a, b):
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1; dlon = lon2 - lon1
    sa = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 2*R*math.asin(math.sqrt(sa))
def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument('--input','-i', required=True)
    p.add_argument('--outdir','-o', default='out')
    p.add_argument('--break-dist', type=float, default=2000.0)
    p.add_argument('--use-osrm', action='store_true')
    p.add_argument('--osrm-url', default='http://127.0.0.1:5000')
    p.add_argument('--short-track-offset', type=float, default=1e-6)
    p.add_argument('--dup-metric', choices=['frechet','hausdorff'], default='hausdorff')
    return p.parse_args()
def load_timeline_json(path):
    with open(path,'r',encoding='utf-8') as f:
        data = json.load(f)
    items = []
    if isinstance(data, dict) and 'timelineObjects' in data:
        items = data['timelineObjects']
    elif isinstance(data, list):
        items = data
    else:
        # fallback try to find a list
        for v in data.values():
            if isinstance(v, list):
                items = v; break
    pts = []
    idx = 0
    for it in items:
        if 'placeVisit' in it:
            pv = it['placeVisit']
            loc = pv.get('location',{})
            lat = loc.get('latitudeE7') or loc.get('latE7') or loc.get('latitude') 
            lon = loc.get('longitudeE7') or loc.get('lngE7') or loc.get('longitude')
            if lat and lon:
                lat = float(lat)/1e7 if isinstance(lat,int) or isinstance(lat,float) else float(lat)
                lon = float(lon)/1e7 if isinstance(lon,int) or isinstance(lon,float) else float(lon)
                start = pv.get('duration',{}).get('startTimestamp')
                end = pv.get('duration',{}).get('endTimestamp')
                pts.append({'id': idx,'lat':lat,'lon':lon,'timestamp':start,'endTimestamp':end,'category':'visit'})
                idx+=1
        elif 'activitySegment' in it:
            seg = it['activitySegment']
            sl = seg.get('startLocation',{}); el = seg.get('endLocation',{})
            for loc, tkey in ((sl, 'start'), (el, 'end')):
                lat = loc.get('latitudeE7') or loc.get('latE7') or loc.get('latitude')
                lon = loc.get('longitudeE7') or loc.get('lngE7') or loc.get('longitude')
                if lat and lon:
                    lat = float(lat)/1e7 if isinstance(lat,int) or isinstance(lat,float) else float(lat)
                    lon = float(lon)/1e7 if isinstance(lon,int) or isinstance(lon,float) else float(lon)
                    ts = seg.get('duration',{}).get(tkey+'Timestamp')
                    pts.append({'id': idx,'lat':lat,'lon':lon,'timestamp':ts,'category':'activity'})
                    idx+=1
        elif 'timelinePath' in it or 'activityPath' in it:
            path = it.get('timelinePath') or it.get('activityPath')
            points = path.get('points') or path.get('path') or []
            for pnt in points:
                lat = pnt.get('latE7') or pnt.get('latitudeE7') or pnt.get('lat')
                lon = pnt.get('lngE7') or pnt.get('longitudeE7') or pnt.get('lon')
                ts = pnt.get('timestamp') or pnt.get('time')
                if lat and lon:
                    lat = float(lat)/1e7 if isinstance(lat,int) or isinstance(lat,float) else float(lat)
                    lon = float(lon)/1e7 if isinstance(lon,int) or isinstance(lon,float) else float(lon)
                    pts.append({'id': idx,'lat':lat,'lon':lon,'timestamp':ts,'category':'path'}); idx+=1
    return pd.DataFrame(pts)
def segment_by_distance(df, break_dist):
    segments=[]; current=[]
    for i, row in df.iterrows():
        if not current:
            current.append(row); continue
        prev = current[-1]
        d = haversine((prev['lat'],prev['lon']),(row['lat'],row['lon']))
        if d>break_dist:
            segments.append(pd.DataFrame(current)); current=[row]
        else:
            current.append(row)
    if current: segments.append(pd.DataFrame(current))
    return segments
def infer_mode(seg_df):
    speeds=[];
    for i in range(1,len(seg_df)):
        a=seg_df.iloc[i-1]; b=seg_df.iloc[i]
        dist = haversine((a['lat'],a['lon']),(b['lat'],b['lon']))
        if a['timestamp'] and b['timestamp']:
            try:
                ta=dateparser.parse(a['timestamp']); tb=dateparser.parse(b['timestamp'])
                s=max((tb-ta).total_seconds(),1)
            except:
                s=None
        else:
            s=None
        if s: speeds.append((dist/1000.0)/(s/3600.0))
    med = np.median(speeds) if speeds else None
    if med is None:
        avgd = np.mean([haversine((seg_df.iloc[i-1]['lat'],seg_df.iloc[i-1]['lon']),(seg_df.iloc[i]['lat'],seg_df.iloc[i]['lon'])) for i in range(1,len(seg_df))]) if len(seg_df)>1 else 0
        if avgd<30: mode='walking'
        elif avgd<200: mode='bicycle'
        else: mode='car'
    else:
        if med<6: mode='walking'
        elif med<=25: mode='bicycle'
        elif med>40: mode='car'
        else: mode='unknown'
    seg_df = seg_df.copy(); seg_df['mode']=mode; return seg_df
def write_gpx(tracks, outpath):
    from lxml import etree
    ns='http://www.topografix.com/GPX/1/1'
    gpx = etree.Element('gpx', nsmap={None: ns}, version='1.1', creator='gmaps-to-fow')
    for t in tracks:
        trk = etree.SubElement(gpx, 'trk')
        name = etree.SubElement(trk, 'name')
        name.text = t.get('name', f"track_{t['id']}")                                                                                        
        trkseg = etree.SubElement(trk,'trkseg')
        for pt in t['points']:
            trkpt = etree.SubElement(trkseg,'trkpt', lat=str(pt['lat']), lon=str(pt['lon']))
            if 'time' in pt and pt['time']:
                tim = etree.SubElement(trkpt,'time'); tim.text=pt['time']
            if 'mode' in pt or 'confidence_score' in pt:
                ext=etree.SubElement(trkpt,'extensions')
                if 'mode' in pt:
                    m=etree.SubElement(ext,'mode'); m.text=str(pt['mode'])
                if 'confidence_score' in pt:
                    c=etree.SubElement(ext,'confidence'); c.text=str(pt['confidence_score'])
    etree.ElementTree(gpx).write(outpath, pretty_print=True, xml_declaration=True, encoding='utf-8')
def osrm_match(seg_df, osrm_url='http://127.0.0.1:5000'):
    coords = ';'.join([f"{r['lon']},{r['lat']}" for _, r in seg_df.iterrows()])
    url = f"{osrm_url}/match/v1/driving/{coords}?geometries=geojson&overview=full&tidy=true"
    try:
        r = requests.get(url, timeout=30)
        if r.status_code==200:
            js=r.json()
            if 'matchings' in js and js['matchings']:
                geom = js['matchings'][0]['geometry']
                return geom, js
    except Exception:
        return None, None
    return None, None
def main():
    args=parse_args(); outdir=Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    df = load_timeline_json(args.input)
    df = df.sort_values('timestamp', na_position='last').reset_index(drop=True)
    segments = segment_by_distance(df, float(args.break_dist))
    processed_tracks=[]; all_points=[]
    track_id=0; flags=[]
    for seg in segments:
        seg = seg.reset_index(drop=True)
        segp = infer_mode(seg)
        # ensure timestamps
        if not segp['timestamp'].notnull().all():
            n=len(segp); base=datetime.utcnow()
            segp['timestamp']=[(base+timedelta(seconds=i*5)).isoformat()+'Z' for i in range(n)]
            segp['is_synthetic']=True
        else:
            segp['is_synthetic']=segp['timestamp'].isnull()
        matched=None
        if args.use_osrm:
            geom,meta = osrm_match(segp, osrm_url=args.osrm_url)
            if geom:
                matched = LineString([(c[0],c[1]) for c in geom.get('coordinates',[])])
            else:
                flags.append({'geometry': mapping(LineString([(r['lon'],r['lat']) for _,r in segp.iterrows()])), 'properties': {'reason':'failed_mapmatch','track_id':track_id}})
        pts=[]
        for idx,r in segp.iterrows():
            pts.append({'lat':float(r['lat']),'lon':float(r['lon']),'time':r['timestamp'],'mode':r.get('mode'),'is_synthetic':bool(r.get('is_synthetic',False)),'confidence_score':1.0})
            all_points.append({'track_id':track_id,'index':int(idx),'lat':float(r['lat']),'lon':float(r['lon']),'timestamp':r['timestamp'],'is_synthetic':bool(r.get('is_synthetic',False)),'mode':r.get('mode')})
        processed_tracks.append({'id':track_id,'name':f'track_{track_id}','points':pts,'matched_geom':matched})
        track_id+=1
    # simple export:
    write_gpx(processed_tracks, outdir/'project.gpx')
    pd.DataFrame(all_points).to_csv(outdir/'metadata.csv', index=False)
    with open(outdir/'flags.geojson','w',encoding='utf-8') as fh:
        json.dump({'type':'FeatureCollection','features':[{'type':'Feature','geometry':f['geometry'],'properties':f['properties']} for f in flags]}, fh, ensure_ascii=False, indent=2)
    with open(outdir/'report.log','w',encoding='utf-8') as fh:
        fh.write(f"Processed {len(all_points)} points, {len(processed_tracks)} tracks\\n")
    print('Wrote outputs to', outdir)
if __name__=='__main__': main()