#! python 2
# -*- coding: utf-8 -*-
"""Rhino 8/9 IronPython. Lengths in mm, hinge draft in degrees from vertical."""
import os
import math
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


class MoldCancelled(Exception):
    pass


ANGLE = u"경첩 각도"
COMMON = [u"박스 Z축 길이", u"석고벽 높이", u"석고벽 두께", u"석고벽 날개 길이"]
BOX = COMMON + [u"박스와 석고벽 공차", u"경첩 가로 길이", u"경첩 세로 길이", u"경첩 높이", ANGLE]
ROUND = COMMON + [u"원과 석고벽 공차", u"경첩 깊이", u"경첩 너비", u"경첩 높이", ANGLE]

DEFAULTS = {ANGLE: 30.0, u"박스 Z축 길이": 30.0, u"석고벽 높이": 150.0,
            u"박스와 석고벽 공차": 0.2, u"원과 석고벽 공차": 0.2}


# Use fixed-width diagrams with the plane labeled in Korean.
GUIDES = [
    (u"옆면 · 그려둔 커브에서 몰드의 몸체 바닥까지 내려가는 높이",
     u"그려둔 커브 +-------------+  ^\n"
     "            |             |  |\n"
     "            |             |  ?\n"
     "            +-------------+  v"),
    (u"옆면 · 그려둔 커브에서 석고벽 위쪽 끝까지 올라가는 높이",
     "                      +--+  ^\n"
     "                      |  |  ?\n"
     "                      |  |  |\n"
     u"그려둔 커브 +-------+ |  |  v\n"
     "            +-------+ +--+"),
    (u"위에서 본 단면 · 석고벽 안쪽 면부터 바깥 면까지",
     "                 <--?-->\n"
     "  +---------+    +-----+\n"
     "  |         |    |#####|\n"
     "  +---------+    +-----+"),
    (u"위에서 본 모습 · 석고벽 날개는 클램프로 잡아 고정하는 부위입니다.\n석고벽 바깥쪽에서 날개 끝까지의 길이를 정합니다.",
     "  ^  +---+\n"
     "  ?  |###|\n"
     "  v  |###+-------------+\n"
     "     |#################|\n"
     "     +-----------------+"),
    (u"위에서 본 단면 · 몰드의 몸체와 석고벽 사이 한쪽 틈",
     "            <--?-->\n"
     "  +---------+     +----+\n"
     "  |         |     |####|\n"
     "  +---------+     +----+"),
    (u"위에서 본 경첩 밑면 · 몰드의 몸체 외곽에서 안쪽으로 들어오는 거리",
     "  +--------------------+\n"
     "  |           +--------+\n"
     "  |           |<--?--->|\n"
     "  |           +--------+\n"
     "  +--------------------+"),
    (u"위에서 본 경첩 밑면 · 중심선에서 한쪽 끝까지 (전체는 두 배)",
     "  +--------------------+\n"
     "  |           +--------+  ^\n"
     "  |           |        |  ?\n"
     "  |- - - - - -|- - - - |  v\n"
     "  |           |        |\n"
     "  |           +--------+\n"
     "  +--------------------+"),
    (u"옆면 · 그려둔 커브에서 경첩 꼭대기까지 올라가는 높이",
     "                _______      ^\n"
     "               /       \\     ?\n"
     u"그려둔 커브 +-+---------+-+  v\n"
     "            |             |"),
    (u"경첩 단면 · 점선은 수직선입니다. 안쪽 면과 양 끝면에 적용합니다.",
     "       :    +--------\n"
     "       : ? /\n"
     "       :  /\n"
     "       : /\n"
     "  -----+-------------"),
]


def guide(name, is_round):
    index = (ROUND if is_round else BOX).index(name)
    caption, art = GUIDES[index]
    if is_round and index == 5:
        caption = u"원형 경첩 · 원의 오른쪽 끝에서 안쪽으로 들어오는 깊이"
        art = "          .--.\n        / +---.\n       |  |<?->)\n        \\ +---'\n          '--'"
    if is_round and index == 6:
        art = "          .--.\n        / +---.  ^\n       |  |   |  ?\n       |- |- -)  v\n       |  |   |\n        \\ +---'\n          '--'"
    return caption, art


def show_step(dialog):
    return dialog.ShowModal(Rhino.UI.RhinoEtoApp.MainWindow)


def valid_value(value, lo, hi, places):
    return lo <= value <= hi and abs(value - round(value, places)) <= 1e-8


def ask_value(prompt, default, lo, hi, caption, art, places):
    import Eto.Forms as F
    import Eto.Drawing as E
    dialog = F.Dialog[bool]()
    try:
        dialog.Title = u"몰드 수치값"
        layout = F.DynamicLayout()
        layout.Padding = E.Padding(18)
        layout.Spacing = E.Size(10, 10)
        layout.AddRow(F.Label(Text=prompt))
        layout.AddRow(F.Label(Text=caption))
        preview = F.Label(Text=art, Font=E.Font(E.FontFamilies.Monospace, 13))
        layout.AddRow(preview)
        layout.AddRow(F.Label(Text=u"? 표시가 이번 수치값입니다. 그림은 실제 비율과 다릅니다."))
        field = F.TextBox(Text=u"%g" % default)
        layout.AddRow(field)
        error = F.Label(Text=u"기본값 %g · 입력한 수치값은 Enter로 확정합니다." % default)
        layout.AddRow(error)
        ok = F.Button(Text=u"확인")
        cancel = F.Button(Text=u"취소")
        def accept(sender, event):
            try:
                value = float(field.Text)
                if not valid_value(value, lo, hi, places):
                    raise ValueError()
            except ValueError:
                error.Text = u"%g~%g 범위에서 소수점 %d자리까지 입력하세요." % (lo,hi,places)
                return
            dialog.Close(True)
        ok.Click += accept
        cancel.Click += lambda sender,event: dialog.Close(False)
        dialog.DefaultButton = ok
        dialog.AbortButton = cancel
        layout.AddSeparateRow(None, cancel, ok)
        dialog.Content = layout
        def focus_input(sender, event):
            field.Focus()
            field.SelectAll()
        dialog.Shown += focus_input
        if show_step(dialog):
            return float(field.Text)
    finally:
        dialog.Dispose()


def request_settings(sliders, dims, settings):
    order = ROUND if D in dims else BOX
    if set(sliders) != set(order).union(dims):
        raise ValueError(u"몰드 템플릿의 수치값 목록을 확인하세요.")
    for name in settings:
        if name not in order:
            raise ValueError(u"알 수 없는 수치값: " + name)

    changes = {}
    missing = [name for name in order if name not in settings]
    for name in list(settings) + missing:
        s = sliders[name]
        lo, hi = float(s.Slider.Minimum), float(s.Slider.Maximum)
        places = 3 if str(s.Slider.Type) == "Integer" else s.Slider.DecimalPlaces
        if name == ANGLE:
            lo, hi, places = 0.0, 89.999, 3
        if name == u"경첩 높이":
            lo = max(lo, 0.001)
        if name in settings:
            value = float(settings[name])
            if not valid_value(value, lo, hi, places):
                raise ValueError(u"%s 범위 %g~%g, 소수점 %d자리까지" % (name,lo,hi,places))
        else:
            step = missing.index(name) + 1
            label = u"몰드의 몸체 높이" if name == u"박스 Z축 길이" else name
            if name in (BOX[4], ROUND[4]):
                label = u"몰드의 몸체와 석고벽 사이 한쪽 공차"
            if name == ANGLE:
                label = u"경첩 각도 (수직 기준)"
            unit = u"°" if name == ANGLE else u" mm"
            default = DEFAULTS.get(name, float(s.CurrentValue))
            prompt = u"[%d/%d] %s 수치값 (%g~%g%s)" % (step, len(missing), label, lo, hi, unit)
            caption, art = guide(name, D in dims)
            value = ask_value(prompt, default, lo, hi, caption, art, places)
            if value is None:
                raise MoldCancelled()
        changes[name] = value
    return changes


def hinge_parameters(values):
    angle = values[ANGLE]
    height = values[u"경첩 높이"]
    box = X in values
    depth = values[u"경첩 가로 길이" if box else u"경첩 깊이"]
    span = values[u"경첩 세로 길이" if box else u"경첩 너비"]
    inset = height * math.tan(math.radians(angle))
    if inset >= min(depth, span):
        raise ValueError(u"경첩 윗면이 사라집니다. 높이 또는 각도를 줄여 주세요.")
    ratio = 1.0 - inset / span
    if ratio < (0.2 if box else 0.5):
        raise ValueError(u"경첩 끝면이 템플릿 범위를 벗어납니다. 높이 또는 각도를 줄여 주세요.")
    return (10 * ratio if box else 1 / ratio), inset


def equal_draft(body, inset):
    # GH sets the end slopes. Rebuild the inner plane and its two neighbors
    # per hinge, retaining the original outer wall and capping the top loops.
    tol = 0.0001
    bounds = body.GetBoundingBox(True)
    pieces = []
    changed = 0
    for face in body.Faces:
        part = face.DuplicateFace(False)
        points = part.DuplicateVertices()
        if not points or max(p.Z for p in points) < tol:
            pieces.append(part)
            continue
        if min(p.Z for p in points) > tol:
            continue
        if not face.IsPlanar(tol) or len(points) != 4:
            pieces.append(part)
            continue
        low = sorted([p for p in points if p.Z < tol], key=lambda p: (abs(p.X), p.Y))
        high = sorted([p for p in points if p.Z >= tol], key=lambda p: (abs(p.X), p.Y))
        if len(low) != 2 or len(high) != 2:
            raise ValueError(u"경첩 면의 꼭짓점을 확인하세요.")
        inner = abs(low[0].Y-low[1].Y) > tol
        if inner and abs(low[0].X-bounds.Center.X) >= bounds.Diagonal.X/2-tol:
            pieces.append(part)
            continue
        if inner:
            low.sort(key=lambda p:p.Y)
            high.sort(key=lambda p:p.Y)
        for i in range(2 if inner else 1):
            p = high[i]
            high[i] = G.Point3d(low[i].X + math.copysign(inset,low[i].X), p.Y, p.Z)
        if inner:
            pieces.append(G.Brep.CreateFromCornerPoints(low[0],low[1],high[1],high[0],tol))
        else:
            # Keep the curved intersection with a cylindrical outer wall.
            edge, = [e for e in part.Edges if min(e.PointAtStart.DistanceTo(low[1]),
                      e.PointAtEnd.DistanceTo(low[1])) < tol and
                      min(e.PointAtStart.DistanceTo(high[1]),e.PointAtEnd.DistanceTo(high[1])) < tol]
            boundary = [edge.DuplicateCurve(), G.PolylineCurve([high[1], high[0], low[0], low[1]])]
            loop, = G.Curve.JoinCurves(boundary,tol)
            end, = G.Brep.CreatePlanarBreps(loop,tol)
            pieces.append(end)
        changed += 1
    joined = G.Brep.JoinBreps(pieces,tol)
    if changed != 6 or not joined or len(joined) != 1:
        raise ValueError(u"경첩 경사면 연결 실패")
    result = joined[0].CapPlanarHoles(tol)
    if not result or not result.IsSolid or not result.IsValid:
        raise ValueError(u"경첩 윗면 닫기 실패")
    if result.SolidOrientation == G.BrepSolidOrientation.Inward:
        result.Flip()
    return result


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
        changes = request_settings(sliders, dims, settings)
        changes.update(dims)
        angle = changes[ANGLE]
        changes[ANGLE], inset = hinge_parameters(changes)
        sliders[ANGLE].Slider.Type = GH.GUI.Base.GH_SliderAccuracy.Float
        sliders[ANGLE].Slider.DecimalPlaces = 6
        for name,value in changes.items():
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
                brep = equal_draft(brep, inset)
                bb = brep.GetBoundingBox(True)
                if max(abs(bb.Diagonal.X-dims.get(X,dims.get(D))),abs(bb.Diagonal.Y-dims.get(Y,dims.get(D))),abs(bb.Center.X),abs(bb.Center.Y)) > .002:
                    raise ValueError(u"커브 치수와 몰드의 몸체가 일치하지 않습니다.")
            if not brep.Transform(transform) or not brep.IsValid or not brep.IsSolid:
                raise ValueError(u"닫힌 솔리드 확인 실패: "+p.NickName)
            result[p.NickName]=brep
        if set(result)!=set(("R","B")):
            raise ValueError(u"R/B 출력을 확인하세요.")
        values = {k:float(v.CurrentValue) for k,v in sliders.items()}
        values[ANGLE] = angle
        return kind, values, result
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
        try:
            layer,ids,values = generate(source)
            print(layer)
        except MoldCancelled:
            print(u"몰드 생성을 취소했습니다.")
