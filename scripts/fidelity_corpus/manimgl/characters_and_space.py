from manim_imports_ext import *
from _2023.optics import WaveMachine


class ClassroomQuestion(TeacherStudentsScene):
    def construct(self):
        morty = self.teacher
        self.play(
            morty.change("raise_right_hand"),
            self.change_students("pondering", "erm", "confused"),
        )
        equation = Tex(R"e^{i\pi} = -1", font_size=72)
        equation.move_to(self.hold_up_spot, DOWN)
        self.play(Write(equation))
        randy = Randolph(height=3)
        randy.to_corner(DL)
        self.play(FadeIn(randy), randy.animate.look_at(equation))
        self.play(Blink(randy))
        self.wait(2)


class SphereOrbit(InteractiveScene):
    def construct(self):
        frame = self.frame
        axes = ThreeDAxes((-3, 3), (-3, 3), (-2, 2))
        frame.reorient(-30, 70)
        sphere = Sphere(radius=1.5, resolution=(101, 51))
        sphere.set_color(BLUE_D, 0.6)
        sphere.set_shading(0.2, 0.2, 0.2)
        label = TexText("A sphere").to_edge(UP)
        label.fix_in_frame()

        self.add(axes)
        self.play(ShowCreation(sphere))
        self.play(Write(label))
        self.play(frame.animate.reorient(20, 60, 0, ORIGIN, 6), run_time=2)
        frame.add_ambient_rotation(5 * DEG)
        self.wait(1)
