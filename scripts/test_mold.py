#! python 2
# -*- coding: utf-8 -*-
"""Run with Rhino RunPythonScript. No active-document geometry or files are changed."""
import imp
import math
import os
import Rhino as R
from Rhino import Geometry as G

mold = imp.load_source("choi_mold", os.path.join(os.path.dirname(__file__), "mold.py"))


def check(unit):
    doc = R.RhinoDoc.CreateHeadless(None)
    try:
        doc.AdjustModelUnitSystem(unit, False)
        mm = R.RhinoMath.UnitScale(R.UnitSystem.Millimeters, unit)
        plane = G.Plane(G.Point3d(131, -72, 34), G.Vector3d(1, 2, 3))
        plane.Rotate(math.radians(31), plane.ZAxis)
        cases = [
            (G.Rectangle3d(plane, 106.75*mm, 135*mm).ToNurbsCurve(), 106.75, 135, 22, 3),
            (G.ArcCurve(G.Circle(plane, 80*mm)), 160, 160, 30, 5),
        ]
        for curve, width, depth, z, hinge in cases:
            source = doc.Objects.AddCurve(curve)
            layer, ids, values = mold.generate(source, {u"석고벽 높이": 67}, doc)
            assert len(ids) == 2 and doc.Objects.FindId(source) is not None
            for key in ids:
                obj = doc.Objects.FindId(key)
                assert obj.Geometry.IsValid and obj.Geometry.IsSolid
                assert obj.Attributes.GetUserString("SourceCurve") == str(source)
            frame = mold.measure(curve, doc)[2]
            body, wall = [doc.Objects.FindId(k).Geometry.GetBoundingBox(frame) for k in ids]
            actual = [body.Diagonal.X, body.Diagonal.Y, body.Min.Z, body.Max.Z,
                      body.Center.X, body.Center.Y, wall.Min.X, wall.Max.Z]
            expected = [width, depth, -z, hinge, 0, 0, 0, 67]
            assert max(abs(a/mm-b) for a,b in zip(actual, expected)) < 0.002, (layer, actual)
            print("PASS {0} {1}".format(unit, layer))
    finally:
        doc.Dispose()


if __name__ == "__main__":
    print(R.RhinoApp.Version)
    check(R.UnitSystem.Millimeters)
    check(R.UnitSystem.Centimeters)
