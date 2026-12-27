#! python 2
# -*- coding: utf-8 -*-
"""Run with Rhino RunPythonScript. No active-document geometry or files are changed."""
import imp
import math
import os
import Rhino as R
from Rhino import Geometry as G

mold = imp.load_source("choi_mold", os.path.join(os.path.dirname(__file__), "mold.py"))


def check_inputs(source, doc, is_box):
    original = mold.ask_value
    calls = []
    def answer(prompt, default, lo, hi, caption, art, places):
        assert caption and art.count("?") == 1 and len(art.splitlines()) >= 3
        calls.append(prompt)
        if len(calls) == 1:
            return None
        if u"석고벽 높이" in prompt:
            assert default == 150
        return default
    try:
        mold.ask_value = answer

        before = doc.Layers.Count, doc.Objects.Count
        try:
            mold.generate(source, None, doc)
            raise AssertionError("cancel ignored")
        except mold.MoldCancelled:
            assert before == (doc.Layers.Count, doc.Objects.Count)
        result = mold.generate(source, None, doc)
        prompts = calls[1:]
        assert len(prompts) == 9
        assert all(p.startswith("[%d/9]" % i) for i,p in enumerate(prompts,1))
        assert u"몰드의 몸체 높이" in prompts[0] and u"수직 기준" in prompts[-1]
        assert u"몰드의 몸체" in prompts[4]
        assert (u"경첩 가로 길이" if is_box else u"경첩 깊이") in prompts[5]
        settings = {k:v for k,v in result[2].items() if k not in (mold.X,mold.Y,mold.D)}
        assert len(settings) == 9 and settings[mold.ANGLE] == 30
        clearance = u"박스와 석고벽 공차" if is_box else u"원과 석고벽 공차"
        assert settings[clearance] == 0.2

        curve = doc.Objects.FindId(source).Geometry
        assert mold.solve(curve, doc, settings)[1] == result[2]
        assert len(calls) == 10
        del settings[u"석고벽 높이"]
        settings[clearance] = 0.25
        try:
            mold.solve(curve, doc, settings)
            raise AssertionError("invalid precision accepted")
        except ValueError as error:
            assert clearance in unicode(error)
        assert len(calls) == 10
        settings[clearance] = 0.2
        assert mold.solve(curve, doc, settings)[1] == result[2]
        assert len(calls) == 11 and calls[-1].startswith("[1/1]") and u"석고벽 높이" in calls[-1]
        return result
    finally:
        mold.ask_value = original


def check_diagrams():
    original = mold.show_step
    def inspect(dialog):
        assert dialog.Content and dialog.DefaultButton and dialog.AbortButton
        return True
    try:
        mold.show_step = inspect
        for is_round in (False, True):
            for i, name in enumerate(mold.ROUND if is_round else mold.BOX):
                caption, art = mold.guide(name, is_round)
                assert art.count("?") == 1
                if i in (0, 1, 7):
                    assert u"그려둔 커브" in art and u"그려둔 커브" in caption
                if i == 3:
                    assert u"클램프로 잡아 고정" in caption
                assert mold.ask_value(name, 2, 0, 10, caption, art, 3) == 2
    finally:
        mold.show_step = original


def check(unit):
    assert not mold.valid_value(501, 0, 500, 3)
    assert mold.valid_value(150, 0, 500, 3)
    check_diagrams()
    doc = R.RhinoDoc.CreateHeadless(None)
    try:
        doc.AdjustModelUnitSystem(unit, False)
        mm = R.RhinoMath.UnitScale(R.UnitSystem.Millimeters, unit)
        plane = G.Plane(G.Point3d(131, -72, 34), G.Vector3d(1, 2, 3))
        plane.Rotate(math.radians(31), plane.ZAxis)
        cases = [
            (G.Rectangle3d(plane, 106.75*mm, 135*mm).ToNurbsCurve(), 106.75, 135, 30, 3),
            (G.ArcCurve(G.Circle(plane, 80*mm)), 160, 160, 30, 5),
        ]
        for curve, width, depth, z, hinge in cases:
            source = doc.Objects.AddCurve(curve)
            layer, ids, values = check_inputs(source, doc, width != depth)
            assert len(ids) == 2 and doc.Objects.FindId(source) is not None
            for key in ids:
                obj = doc.Objects.FindId(key)
                assert obj.Geometry.IsValid and obj.Geometry.IsSolid
                assert obj.Attributes.GetUserString("SourceCurve") == str(source)
            frame = mold.measure(curve, doc)[2]
            body, wall = [doc.Objects.FindId(k).Geometry.GetBoundingBox(frame) for k in ids]
            actual = [body.Diagonal.X, body.Diagonal.Y, body.Min.Z, body.Max.Z,
                      body.Center.X, body.Center.Y, wall.Min.X, wall.Max.Z]
            expected = [width, depth, -z, hinge, 0, 0, 0, 150]
            assert max(abs(a/mm-b) for a,b in zip(actual, expected)) < 0.002, (layer, actual)
            sample = frame.PointAt(width*mm/2, 0, -z*mm/2)
            nearest = doc.Objects.FindId(ids[1]).Geometry.ClosestPoint(sample)
            assert abs(sample.DistanceTo(nearest)/mm - 0.2) < 0.002
            slopes = []
            for face in doc.Objects.FindId(ids[0]).Geometry.Faces:
                ok, plane_face = face.TryGetPlane(0.0001*mm)
                if ok:
                    vertical = abs(plane_face.Normal * frame.Normal)
                    if 0.001 < vertical < 0.999:
                        slopes.append(math.degrees(math.asin(vertical)))
            assert len(slopes) == 6 and all(abs(a-30)<0.001 for a in slopes), slopes
            print("PASS {0} {1}".format(unit, layer))
    finally:
        doc.Dispose()


if __name__ == "__main__":
    print(R.RhinoApp.Version)
    check(R.UnitSystem.Millimeters)
    check(R.UnitSystem.Centimeters)
