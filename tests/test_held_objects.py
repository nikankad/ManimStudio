"""Objects the code makes several to a line, keeps on self, or holds in lists and dictionaries."""

from mathengine import codegen, importer, runtime

SRC = '''from manim import *


class A(Scene):
    def construct(self):
        # two shapes
        a, b = Dot(), Square(side_length=2).shift(RIGHT)  # hi
        self.sq = Square()
        self.sq.shift(UP).set_color(RED)
        self.add(self.sq)

        c, self.d = (
            Circle(),
            Text("x"),
        )
        c.shift(LEFT)
        dots = [Dot(i * RIGHT) for i in range(3)]
        shapes = {"a": Square(), "b": [Circle()]}
        self.add(*dots, shapes["a"], *shapes["b"])
        self.play(FadeIn(a, b), self.sq.animate.shift(DOWN), run_time=0.5)
        self.sq[0].set_color(BLUE)
        self.wait(0.5)
'''


def read():
    return importer.import_code(SRC).doc


def write(doc):
    return codegen.generate(doc, latex=True).source


def test_they_are_objects_and_come_back_as_written():
    doc = read()
    assert [o["name"] for o in doc["objects"]] == ["a", "b", "self.sq", "c", "self.d"]
    assert doc["objects"][1]["args"] == {"side_length": "2"} and doc["objects"][2]["chain"] == ".shift(UP).set_color(RED)"
    assert write(doc) == SRC


def test_a_changed_one_keeps_the_line():
    doc = read()
    doc["objects"][1]["args"]["side_length"] = "3"
    doc["objects"][0]["pos"] = [1, 2, 0]
    src = write(doc)
    assert "a, b = Dot(), Square(side_length=3).shift(RIGHT)\n        a.move_to(np.array([1, 2, 0]))  # hi\n" in src, src
    again = importer.import_code(src).doc
    assert [o["name"] for o in again["objects"]] == ["a", "b", "self.sq", "c", "self.d"] and again["objects"][0]["pos"][:2] == [1, 2]


def test_one_taken_out_of_the_line():
    doc = read()
    doc["objects"] = [o for o in doc["objects"] if o["name"] != "a"]
    assert "        b = Square(side_length=2).shift(RIGHT)" in write(doc)
    # one built from another of them can't be on its line any more
    doc = read()
    doc["objects"][1]["chain"] = ".next_to(a)"
    doc["objects"][1].pop("chain_layout", None)
    src = write(doc)
    assert "a, b = " in src and "b.next_to(a)" in src, src
    doc["objects"][1]["ctor"], doc["objects"][1]["args"] = "SurroundingRectangle", {"*": "a"}
    src = write(doc)
    assert "        a = Dot()\n" in src and "        b = SurroundingRectangle(a)" in src, src


def test_reading_again_keeps_who_they_are():
    doc = read()
    again = importer.import_code(SRC.replace("Text(\"x\")", "Text(\"xy\")"), base=doc).doc
    assert [o["id"] for o in again["objects"]][:3] == [o["id"] for o in doc["objects"]][:3]


def test_names_on_self():
    assert codegen.names_in("self.sq.get_center() + a") >= {"self.sq", "a"}


def test_what_variables_hold_can_be_picked():
    doc = read()
    res = runtime.run(doc, 0.75, render=False)
    assert res.error is None, res.error
    step = {s["target"]: s["id"] for s in doc["timeline"] if s["kind"] == "assign"}
    assert [(m["name"], m["step"]) for m in res.made] == [
        ("dots[0]", step["dots"]), ("dots[1]", step["dots"]), ("dots[2]", step["dots"]), ('shapes["a"]', step["shapes"]), ('shapes["b"][0]', step["shapes"])]
