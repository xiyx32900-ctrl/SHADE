"""Draw nine vector panels from the published measurements, using ReportLab."""
import argparse
import csv
import math
from pathlib import Path
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

ROOT = Path(__file__).resolve().parents[1]
# Standard PDF fonts keep the script independent of the author's system fonts.
for alias, face in (("Regular", "Helvetica"), ("Bold", "Helvetica-Bold"), ("Calligraphic", "Times-Italic")):
    pdfmetrics.registerFont(pdfmetrics.Font(alias, face, "WinAnsiEncoding"))
INK, AX, GRID = "#141D29", "#394856", "#CDD6DE"
STYLES = {
    "blue": ("#145DA6", "circle", (1.3, 1.75), 1.04),
    "orange": ("#BE4908", "square", (4.05, 2.15), 1.02),
    "green": ("#00725B", "triangle", (), 1.22),
    "purple": ("#8B327C", "diamond", (5.0, 1.6, 1.05, 1.6), 1.02),
}
NAMES = {
    "5a": "offline_setup_latency_full_real",
    "5b": "online_obfuscation_matching_latency_full_real",
    "5c": "end_to_end_latency_full_real",
    "6a": "offline_setup_latency_fig6_full_real",
    "6b": "online_obfuscation_matching_latency_fig6_full_real",
    "6c": "end_to_end_protocol_latency_fig6_full_real",
    "7a": "fig7a_online_latency",
    "7b": "fig7b_initialization_latency",
    "7c": "fig7c_total_communication",
}

PROTOCOLS = ["shade", "apsu", "usenix22", "ccs24"]
SIZES = [10, 13, 15]


def get_panels(summary):
    fixed = ROOT / "results/shade/fig5_6_estimates.csv"
    with fixed.open(newline="") as f:
        estimates = list(csv.DictReader(f))
    with summary.open(newline="") as f:
        measured = list(csv.DictReader(f))
    latency = ("estimated_setup_s","estimated_matching_s","estimated_end_to_end_s")
    for fig, data, field, groups, metrics in [
        ("5", estimates, "bits_per_second", [10**7, 10**8, 10**10], latency),
        ("6", estimates, "small_exp", SIZES, latency),
        ("7", measured, "protocol", PROTOCOLS, ("online_median_s","setup_median_s","communication_MB")),
    ]:
        for suffix, metric in zip("abc", metrics):
            series = []
            for group in groups:
                part = sorted((r for r in data if r.get("figure","7") == fig and r[field] == str(group)),
                              key=lambda r:int(r["large_exp"]))
                if [int(r["large_exp"]) for r in part] != list(range(11,19 if fig=="7" else 21)):
                    raise ValueError(f"Missing or repeated data in Fig. {fig}, group {group}")
                series.append([float(r[metric]) for r in part])
            yield fig+suffix,series


def width(s, size, face="Regular"):
    return pdfmetrics.stringWidth(s, face, size)


def put(c,x,y,s,size=8,face="Regular",ink=INK,align="left"):
    c.setFillColor(HexColor(ink))
    c.setFont(face,size)
    w=width(s,size,face)
    x -= {"left":0,"right":w,"center":w/2}[align]
    c.drawString(x,y,s)
    return x+w


def rule(c,x,y,u,v,color,weight=.5):
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(weight)
    c.line(x,y,u,v)


def runtext(c,x,y,runs,align="left",draw=True):
    length=sum(width(s,sz,f)+pad for s,sz,f,rise,pad in runs)
    if not draw: return length
    x -= {"left":0,"right":length,"center":length/2}[align]
    for s,sz,f,rise,pad in runs:
        x=put(c,x,y+rise,s,sz,f)+pad
    return x


def power(n,sz=7.8):
    return [("2",sz,"Regular",0,0.15),(str(n),sz*.745,"Regular",sz*.395,0)]


def cardinal(sym,sz=8.6):
    return [("|",sz,"Regular",0,.35),(sym,sz*1.03,"Calligraphic",.08,.55),("|",sz,"Regular",0,0)]


def stroke(c,style,vertices):
    color,kind,dash,weight=STYLES[style]
    c.saveState()
    c.setLineJoin(1)
    c.setLineCap(1 if style=="green" else 0)
    c.setStrokeColor(HexColor(color))
    c.setLineWidth(weight)
    c.setDash(list(dash))
    path=c.beginPath()
    path.moveTo(*vertices[0])
    for x,y in vertices[1:]:
        path.lineTo(x,y)
    c.drawPath(path)
    c.restoreState()


def marker(c,style,x,y,scale=1):
    color,kind,_,_=STYLES[style]
    c.saveState()
    c.translate(x,y)
    c.scale(scale,scale)
    c.setStrokeColor(HexColor(color))
    c.setFillColor(HexColor(color if kind=="triangle" else "#FFFFFF"))
    c.setLineWidth(.84)
    c.setLineJoin(1)
    if kind=="circle":
        c.circle(0,0,1.78,stroke=1,fill=1)
    elif kind=="square":
        c.rect(-1.6,-1.6,3.2,3.2,stroke=1,fill=1)
    else:
        points=([(0,2.1),(-2.04,-1.56),(2.04,-1.56)] if kind=="triangle"
                else [(0,2.22),(2.22,0),(0,-2.22),(-2.22,0)])
        p=c.beginPath()
        p.moveTo(*points[0])
        for point in points[1:]:p.lineTo(*point)
        p.close()
        c.drawPath(p,fill=1,stroke=1)
    c.restoreState()


def sample(c,style,x,y,length=13.0):
    stroke(c,style,[(x,y),(x+length,y)])
    marker(c,style,x+length/2,y,1.04)


def legend(c,fig,w,h,styles):
    if fig=="7":
        labels=["SHADE","APSU (’23)","Shuffle PSU (’22)","Unbalanced PSU (’24)"]
        coords=[(2,h-8),(2,h-18.7),(61,h-8),(61,h-18.7)]
        for i,(x,y) in enumerate(coords):
            sample(c,styles[i],x,y+2.75,12)
            end=put(c,x+14.4,y,labels[i],7.8)
            assert end<w-1 and (i>=2 or end<59),(labels[i],end)
        return
    if fig=="5":
        labels=[[(s,8.15,"Regular",0,0)] for s in ("10 Mbps","100 Mbps","10 Gbps")]
    else:
        labels=[cardinal("S",8.4)+[(" = ",8.15,"Regular",0,0)]+power(k,8.25) for k in SIZES]
    widths=[runtext(c,0,0,label,draw=False)+15.2 for label in labels]
    gap=(w-5-sum(widths))/2
    assert gap>3
    x=2.5
    for style,label,ww in zip(styles,labels,widths):
        sample(c,style,x,h-5.9,12.8)
        runtext(c,x+15.2,h-8.7,label)
        x+=ww+gap


def axis_config(key):
    return {
        "5a": ("Setup latency (s)",0,125,[0,30,60,90,120]),
        "5b": ("Matching latency (s)",.21,.262,[.21,.22,.23,.24,.25,.26]),
        "5c": ("End-to-end latency (s)",0,125,[0,30,60,90,120]),
        "6a": ("Setup latency (s)",0,100,[0,20,40,60,80,100]),
        "6b": ("Matching latency (s)",0,8,[0,2,4,6,8]),
        "6c": ("End-to-end latency (s)",0,100,[0,20,40,60,80,100]),
        "7a": ("Online latency (s)",0,6.3,[0,1,2,3,4,5,6]),
        "7b": ("Init. time (s, log scale)",.045,250,[.1,1,10,100]),
        "7c": ("Communication (MB)",0,35,[0,5,10,15,20,25,30,35]),
    }[key]


def endpoint_values(c,styles,ys,series,x0,y0,top):
    # Place labels in a separate right margin. Leaders only move labels, never points.
    ordered=sorted(range(len(ys)),key=lambda j: -ys[j])
    ylabels={}
    ceiling=top-1.9
    for j in ordered:
        ylabels[j]=min(ceiling,ys[j])
        ceiling=ylabels[j]-9.1
    for j in ordered:
        color=STYLES[styles[j]][0]
        ty=ylabels[j]
        if abs(ty-ys[j])>.35:rule(c,x0+2.5,ys[j],x0+5.25,ty,color,.48)
        put(c,x0+6.2,ty-2.62,f"{series[j][-1]:.2f}",7.45,"Bold" if j==0 else "Regular",color)


def end_detail(c,styles,series,left,top):
    # For almost coincident lines, show the three distinct values at the same x.
    x=left+7
    y=top-12.2
    c.setFillColor(HexColor("#FFFFFF"))
    c.rect(x-2.4,y-31.8,48.0,39.7,stroke=0,fill=1)
    runtext(c,x,y,[("At ",7.6,"Regular",0,0)]+cardinal("L",7.9)+[(" = ",7.6,"Regular",0,0)]+power(20,7.7))
    for j,style in enumerate(styles):
        mid=y-7.9-j*9.4
        sample(c,style,x+.35,mid,12)
        put(c,x+42.8,mid-2.65,f"{series[j][-1]:.2f}",7.65,"Regular",STYLES[style][0],"right")


def draw(out,key,series):
    fig=key[0]
    comp=fig=="7"
    styles=["green","orange","blue","purple"] if comp else ["blue","orange","green"]
    w,h=(155,140) if comp else (165,129)
    c=Canvas(str(out/(NAMES[key]+".pdf")),pagesize=(w,h),invariant=1,pageCompression=1,initialFontName="Regular")
    c.setCreator("SHADE experimental evaluation")
    c.setAuthor("SHADE")
    title,lo,hi,ticks=axis_config(key)
    c.setTitle(f"Fig. {key} - {title}")
    left,bottom=30.4,28.0
    top=h-(28.0 if comp else 18.6)
    last=w-(30 if comp else 7.35)
    right=last+(2.5 if comp else 4.5)
    if comp:left=28.2
    start=left+5.2
    n=len(series[0])
    xs=[start+(last-start)*j/(n-1) for j in range(n)]
    log=key=="7b"
    def yy(v):
        if not lo-1e-10 <= v <= hi+1e-10:
            raise ValueError(f"{key}: {v} outside publication axis, update axis_config")
        fraction=(math.log(v/lo)/math.log(hi/lo)) if log else (v-lo)/(hi-lo)
        return bottom+(top-bottom)*fraction
    legend(c,fig,w,h,styles)
    for t in ticks:
        y=yy(t)
        if y>bottom+.1:rule(c,left,y,right,y,GRID,.42)
        rule(c,left-2.0,y,left,y,AX,.54)
        put(c,left-3.6,y-2.6,f"{t:g}",7.65,align="right")
    if log:
        for t in [.05,.2,.5,2,5,20,50,200]:
            rule(c,left-1.2,yy(t),left,yy(t),AX,.45)
            rule(c,left,yy(t),right,yy(t),"#E9EEF2",.34)
    rule(c,left,bottom,left,top,AX,.61)
    rule(c,left,bottom,right,bottom,AX,.61)
    for i,x in enumerate(xs):
        if min(yy(row[i]) for row in series)>bottom+2.5:
            rule(c,x,bottom,x,bottom-1.65,AX,.54)
        runtext(c,x,bottom-11.25,power(i+11,7.65),"center")
    runtext(c,(left+right)*.5,3.9,[("Repository size ",8.9,"Bold",0,0)]+cardinal("L",9.05),"center")
    c.saveState()
    c.translate(8.0,(top+bottom)*.5)
    c.rotate(90)
    put(c,0,0,title,8.1 if key=="7b" else 8.65,"Bold",align="center")
    c.restoreState()
    pts=[[(x, yy(v)) for x,v in zip(xs,values)] for values in series]
    order=[3,2,1,0] if comp else [2,1,0]
    for j in order:
        stroke(c,styles[j],pts[j])
    # Alternate markers only in close clusters. Lines always visit every observation.
    for i,x in enumerate(xs):
        groups=[]
        for j in sorted(range(len(styles)),key=lambda j:pts[j][i][1]):
            if groups and pts[j][i][1]-pts[groups[-1][-1]][i][1]<4.2:
                groups[-1].append(j)
            else:
                groups.append([j])
        for group in groups:
            j=sorted(group)[i%len(group)]
            marker(c,styles[j],*pts[j][i])
    if comp:
        endpoint_values(c,styles,[p[-1][1] for p in pts],series,last,bottom,top)
    elif key[-1] in ("a","c"):
        end_detail(c,styles,series,left,top)
    c.showPage()
    c.save()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--summary", type=Path, default=ROOT/"results/fig7/summary.csv")
    args=p.parse_args()
    out=args.output
    out.mkdir(exist_ok=True,parents=True)
    for key,series in get_panels(args.summary):
        draw(out,key,series)
        print(key, NAMES[key], [round(y[-1],6) for y in series])


if __name__=="__main__":
    main()
