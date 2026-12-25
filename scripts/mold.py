#! python 2
# -*- coding: utf-8 -*-
"""Rhino 8/9 IronPython. All slider values use the template's native units."""
import os
import System
import Rhino
import scriptcontext as sc
import rhinoscriptsyntax as rs
from Rhino import Geometry as G

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = G.Vector3d
X = u"박스 X축 길이"
Y = u"박스 Y축 길이"
D = u"원 지름"


def measure(crv, doc):
    tol = doc.ModelAbsoluteTolerance
    scale = Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Millimeters)
    if str(doc.ModelUnitSystem) in ("None", "Unset", "CustomUnits") or not (scale > 0):
        raise ValueError(u"문서 단위를 확인하세요.")
    if not isinstance(crv, G.Curve) or not crv.IsClosed or not crv.IsPlanar(tol):
        raise ValueError(u"닫힌 평면 직사각형 또는 원 하나를 선택하세요.")
    ok, circle = crv.TryGetCircle(min(tol, 0.001 / scale))
    if ok:
        normal = circle.Plane.Normal
        axis = V.XAxis if abs(normal.X) < 0.99 else V.YAxis
        axis = axis - normal * (axis * normal)
        axis.Unitize()
        center = circle.Center
        dims = {D: 2 * circle.Radius * scale}
        kind = "round"
    else:
        ok, pts = crv.TryGetPolyline()
        if not ok or pts.Count != 5:
            raise ValueError(u"네 직선으로 닫힌 직사각형 또는 정확한 원이 필요합니다.")
        a, b = pts[1] - pts[0], pts[2] - pts[1]
        if min(a.Length, b.Length) <= tol or (pts[0]+b).DistanceTo(pts[3]) > tol or abs(a*b) > tol*min(a.Length,b.Length):
            raise ValueError(u"직사각형의 직각과 마주 보는 변을 확인하세요.")
        dims = {X: a.Length * scale, Y: b.Length * scale}
        center = pts[0] + (a+b)*0.5
        axis = a
        normal = V.CrossProduct(a,b)
        kind = "box"
    normal.Unitize()
    if (normal.Z, normal.Y, normal.X) < (0,0,0):
        normal.Reverse()
    plane = G.Plane(center,axis,V.CrossProduct(normal,axis))
    if not plane.IsValid:
        raise ValueError(u"커브 기준 평면을 만들 수 없습니다.")
    return kind, dims, plane, scale


def solve(crv, doc, settings=None):
    kind, dims, plane, scale = measure(crv,doc)
    settings = settings or {}
    if set(settings).intersection(dims):
        raise ValueError(u"평면 치수는 입력 커브에서 정합니다.")
    gh = Rhino.RhinoApp.GetPlugInObject("Grasshopper")
    if gh is None:
        raise RuntimeError(u"Grasshopper를 불러올 수 없습니다.")
    # Rhino 8 reports no editor even after a successful headless startup.
    ready = "choi-jinseop-ong.gh-headless"
    if not sc.sticky.get(ready) and not gh.IsEditorLoaded():
        gh.RunHeadless()
    import Grasshopper as GH
    K = GH.Kernel
    sc.sticky[ready] = True
    if not K.GH_Document.EnableSolutions:
        raise RuntimeError(u"Grasshopper 전체 계산이 꺼져 있습니다.")
    io = K.GH_DocumentIO()
    if not io.Open(os.path.join(ROOT,"assets",kind+".gh")):
        raise IOError(u"몰드 템플릿 열기 실패")
    graph = io.Document
    try:
        cluster, = [o for o in graph.Objects if o.Name=="Cluster"]
        sliders = {o.NickName:o for o in graph.Objects if o.Name=="Number Slider"}
        changes = dict(settings)
        changes.update(dims)
        for name,value in changes.items():
            if name not in sliders:
                raise ValueError(u"알 수 없는 변수: "+name)
            s = sliders[name]
            lo, hi = float(s.Slider.Minimum), float(s.Slider.Maximum)
            number = float(value)
            if not lo <= number <= hi:
                raise ValueError(u"%s: %g ~ %g" % (name,lo,hi))
            if abs(number-round(number)) > 1e-8 and str(s.Slider.Type)=="Integer":
                s.Slider.Type = GH.GUI.Base.GH_SliderAccuracy.Float
                s.Slider.DecimalPlaces = 3
            s.SetSliderValue(System.Decimal(number))
            if abs(float(s.CurrentValue)-number) > 0.000501:
                raise ValueError(u"슬라이더 정밀도를 확인하세요: "+name)
        graph.Enabled = True
        graph.NewSolution(True,K.GH_SolutionMode.Silent)
        for level in (K.GH_RuntimeMessageLevel.Error,K.GH_RuntimeMessageLevel.Warning):
            messages = list(cluster.RuntimeMessages(level))
            if messages:
                raise ValueError(u" / ".join(messages))
        result = {}
        transform = G.Transform.PlaneToPlane(G.Plane.WorldXY,plane) * G.Transform.Scale(G.Point3d.Origin,1.0/scale)
        for p in cluster.Params.Output:
            items = list(p.VolatileData.AllData(True))
            if len(items)!=1 or not items[0]:
                raise ValueError(u"출력 개수 오류: "+p.NickName)
            brep = items[0].ScriptVariable().DuplicateBrep()
            if p.NickName == "R":
                bb = brep.GetBoundingBox(True)
                if max(abs(bb.Diagonal.X-dims.get(X,dims.get(D))),abs(bb.Diagonal.Y-dims.get(Y,dims.get(D))),abs(bb.Center.X),abs(bb.Center.Y)) > .002:
                    raise ValueError(u"커브 치수와 본체가 일치하지 않습니다.")
            if not brep.Transform(transform) or not brep.IsValid or not brep.IsSolid:
                raise ValueError(u"닫힌 솔리드 확인 실패: "+p.NickName)
            result[p.NickName]=brep
        if set(result)!=set(("R","B")):
            raise ValueError(u"R/B 출력을 확인하세요.")
        return kind, {k:float(v.CurrentValue) for k,v in sliders.items()}, result
    finally:
        graph.Dispose()


def generate(curve_id, settings=None, doc=None):
    doc = doc if doc is not None else sc.doc
    obj = doc.Objects.FindId(curve_id)
    if obj is None:
        raise ValueError(u"현재 문서에서 커브를 찾을 수 없습니다.")
    kind, values, result = solve(obj.Geometry,doc,settings)
    index = 1
    while doc.Layers.FindName("Mold_%02d_%s"%(index,kind)) is not None:
        index += 1
    name = "Mold_%02d_%s"%(index,kind)
    layer = doc.Layers.Add(name,System.Drawing.Color.DarkSlateGray)
    if layer < 0:
        raise RuntimeError(u"레이어 생성 실패")
    ids = []
    try:
        for label in ("R","B"):
            attr = Rhino.DocObjects.ObjectAttributes()
            attr.Name = name+"_"+label
            attr.LayerIndex = layer
            attr.SetUserString("SourceCurve",str(curve_id))
            for key,value in values.items():
                attr.SetUserString(key,str(value))
            guid = doc.Objects.AddBrep(result[label],attr)
            if guid == System.Guid.Empty:
                raise RuntimeError(u"객체 추가 실패")
            ids.append(guid)
    except:
        for guid in ids:
            doc.Objects.Delete(guid,True)
        doc.Layers.Delete(layer,True)
        raise
    doc.Views.Redraw()
    return name,ids,values


if __name__ == "__main__":
    source = rs.GetObject(u"몰드 기준 직사각형 또는 원 하나를 선택하세요",rs.filter.curve,preselect=True)
    if source:
        layer,ids,values = generate(source)
        print(layer)
