"""Random lines of Fontlex Math source, for checking the font against
layout.py: well formed formulas, and the same with characters dropped,
doubled or swapped, the way they look while being typed."""

import random

import layout as L

ATOMS = list("abcdxyzn012349+-=()<>,.'|*/!") + ["\\" + n for n in ("alpha", "pi", "theta", "le", "cdot", "infty", "sum", "to", "pm", "Delta")] + \
    ["\\" + n for n in ("sin", "log", "lim", "oplus", "mid", "langle", "{", "}", "mathbb{R}")]


def formula(rng, depth=0):
    """A random well formed expression."""
    out = []
    for _ in range(rng.randint(1, 4 if depth else 6)):
        r = rng.random()
        if depth < 4 and r < 0.12:
            cmd = "binom" if rng.random() < 0.3 else "frac"
            out.append(f"\\{cmd}{{" + formula(rng, depth + 1) + "}{" + formula(rng, depth + 1) + "}")
        elif depth < 4 and r < 0.2:
            out.append("\\sqrt{" + formula(rng, depth + 1) + "}")
        elif depth < 4 and r < 0.24:
            cmd = L.WIDE_ARROW if rng.random() < 0.3 else "overline"
            out.append(f"\\{cmd}{{" + formula(rng, depth + 1) + "}")
        elif depth < 4 and r < 0.28:
            accent = rng.choice(sorted(L.ACCENTS))
            if accent == "vec" and rng.random() < 0.4:
                arg = rng.choice(["AB", "PQ", "xy", "ABC", "uv"])      # one wide arrow
            else:
                arg = rng.choice(ATOMS) if rng.random() < 0.6 else formula(rng, depth + 1)
            out.append(f"\\{accent}{{" + arg + "}")
        elif depth < 4 and r < 0.4:
            base = rng.choice(ATOMS)
            scripts = rng.sample(["^", "_"], rng.randint(1, 2))
            s = base
            for sc in scripts:
                s += sc + (rng.choice(ATOMS) if rng.random() < 0.5 else "{" + formula(rng, depth + 1) + "}")
            out.append(s)
        elif depth < 4 and r < 0.44:
            out.append("{" + formula(rng, depth + 1) + "}")
        elif depth < 4 and r < 0.47:
            out.append("\\left" + rng.choice(L.LEFT) + formula(rng, depth + 1) + "\\right" + rng.choice(L.RIGHT))
        elif r < 0.51 and not depth:
            out.append(" ")
        else:
            out.append(rng.choice(ATOMS))
    return "".join(out)


def mangle(rng, line):
    """Typing in progress: a prefix, or a character dropped, doubled, or a
    space or brace put in."""
    r = rng.random()
    if not line:
        return line
    i = rng.randrange(len(line))
    if r < 0.25:
        return line[:i]
    if r < 0.45:
        return line[:i] + line[i + 1:]
    if r < 0.6:
        return line[:i] + line[i] + line[i:]
    if r < 0.75:
        return line[:i] + " " + line[i:]
    if r < 0.9:
        return line[:i] + rng.choice("{}^_") + line[i:]
    return line[:i] + rng.choice(("\\frac{", "\\binom{", "\\left(", "\\right)")) + line[i:]


def lines(n, seed=1):
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        line = formula(rng)
        for _ in range(rng.choice((0, 0, 1, 2))):
            line = mangle(rng, line)
        out.append(line)
    return out


EDGES = [
    "", " ", "x", "\\", "\\frac", "\\frac{", "\\frac{}", "\\frac{}{}", "\\frac{a}", "\\frac{a}{", "\\frac{a}b",
    "\\frac {a}{b}", "\\frac{a} {b}", "\\fracx{a}{b}", "\\frac{a}{b}}", "}{", "^", "_", "x^", "x^^2", "x^ 2",
    "x^{}", "x_{}^{}", "{}", "{{{{{x}}}}}", "{{{{x}}}}", "\\sqrt", "\\sqrt{}", "\\sqrt{x", "\\sqrt x",
    "\\frac{\\frac{\\frac{a}{b}}{c}}{d}", "\\frac{\\frac{a}{b}}{\\frac{c}{d}}", "x^{y^{z^{w}}}",
    "\\sqrt{\\sqrt{\\sqrt{x}}}", "\\sqrt{\\sqrt{\\sqrt{\\sqrt{x}}}}", "\\alpha\\beta", "\\alphabet",
    "\\frac{" + "a" * 30 + "}{b}", "\\sqrt{" + "x" * 40 + "}", "x^" + "\\alpha",
    "x=\\frac{-b\\pm\\sqrt{b^2-4ac}}{2a}", "\\sqrt{" + "x" * 23 + "}", "\\sqrt{" + "x" * 24 + "}",    # 30, 30, 31
    "\\frac{a}{b}\\frac{c}{d}", "x_1^2_3^4", "x^1_2^3", "a_{b_{c_{d}}}", "\\frac{a^{b}}{c_{d}}",
    "\\over", "\\overline", "\\overline{}", "\\overline{x", "\\overline x", "\\overlinex{a}", "\\overline{x^2}",
    "\\overline{\\overline{\\overline{x}}}", "\\overline{\\overline{\\overline{\\overline{x}}}}",
    "\\sqrt{\\overline{x}}", "\\overline{\\sqrt{x}}", "\\overline{\\frac{a}{b}}", "\\frac{\\overline{a}}{b}",
    "\\hat", "\\hat{", "\\hat{}", "\\hat{x", "\\hat x", "\\hatx{y}", "\\hat{\\alpha}", "\\vec{v}^2", "\\bar{x}_1",
    "\\tilde{\\hat{x}y}", "\\dot{\\ddot{\\vec{x}}}", "\\hat{\\hat{\\hat{\\hat{x}}}}", "\\hat{\\frac{a}{b}}",
    "\\vec{\\frac{\\hat{a}}{b}}", "\\overline{\\hat{x}}", "\\hat{x^{\\bar{2}}}", "\\hat{\\frac{a}{b",
    "\\binom", "\\binom{", "\\binom{n}", "\\binom{n}{", "\\binom{n}{k}", "\\binom {n}{k}", "\\binom{n} {k}",
    "\\binomial{n}{k}", "\\binom{n}k", "\\binom{}{}", "\\binom{n}{k}}", "\\binom{n+1}{k}", "\\binom{n}{k+1}",
    "\\binom{\\binom{a}{b}}{c}", "\\binom{\\frac{a}{b}}{\\frac{c}{d}}", "\\frac{\\binom{a}{b}}{\\binom{c}{d}}",
    "\\binom{\\binom{\\binom{a}{b}}{c}}{d}", "\\sqrt{\\binom{n}{k}}", "\\overline{\\binom{n}{k}}",
    "\\hat{\\binom{n}{k}}", "x^{\\binom{n}{2}}", "\\binom{n}{k}^2", "\\binom{n}{k}\\binom{a}{b}",
    "\\binom{x^2}{y_1}", "\\binom{" + "n" * 30 + "}{k}",
    "\\vec{AB}", "\\vec{ABC}", "\\vec{AB}^2", "\\vec{AB}_1", "x_{\\vec{AB}}", "\\frac{1}{\\vec{AB}}",
    "\\frac{\\vec{AB}}{\\vec{CD}}", "\\sqrt{\\vec{PQ}}", "\\vec{ab}+\\vec{bc}", "\\hat{\\vec{AB}}", "\\vec{AB",
    "\\vec{A B}", "\\vec{A1}", "\\vec{AB}C", "\\vec{x^2}", "\\vec{\\alpha\\beta}", "\\vec{αβ}", "\\vec {AB}",
    "\\vec{" + "A" * 24 + "}", "\\vec{" + "A" * 25 + "}", "\\vec{{AB}}", "\\vec{\\vec{AB}}", "{{{{\\vec{AB}}}}}",
    "\\overrightarrow{AB}", "\\overrightarrow{x}", "\\overrightarrow{x+1}", "\\overrightarrow{}",
    "\\overrightarrow{AB", "\\overrightarrow", "\\overright{AB}", "\\overrightarrows{AB}",
    "\\overrightarrow{\\frac{a}{b}}", "\\overrightarrow{x^2}", "\\sqrt{\\overrightarrow{x}}",
    "\\overrightarrow{\\overrightarrow{\\overrightarrow{x}}}", "\\overline{\\overrightarrow{AB}}",
    "\\overrightarrow{\\binom{n}{k}}", "\\hat{\\overrightarrow{xy}}", "\\overrightarrow{\\hat{x}y}",
    # symbols and operator names (0.5.5)
    "\\sin", "\\sin x", "\\sinx", "\\sinh", "\\sin^2x", "\\sin_1", "x^\\sin", "\\frac{\\sin x}{x}", "\\frac{\\sin{x}}{x}",
    "\\lim_{x\\to0}", "\\liminf_{n}a_n", "\\log_2n", "\\ln", "\\Pr", "\\inf", "\\inft", "\\infty", "\\int",
    "\\hat{\\sin}", "\\vec{\\sin}", "\\vec{a\\ln}", "\\sqrt{\\exp{x}}", "\\arcsin^{-1}",
    "\\{", "\\}", "\\|", "\\{x\\mid x>0\\}", "\\|v\\|", "\\\\{", "\\{\\frac{a}{b}\\}", "\\frac{\\{a}{b\\}}", "x^\\{", "\\vec{AB\\}",
    "A\\setminus B", "\\Leftrightarrow", "\\longleftarrow", "\\langle x,y\\rangle", "\\lfloor\\frac{n}{2}\\rfloor",
    "\\emptyset\\varnothing", "\\hat{\\oplus}", "\\vec{\\Upsilon\\varpi}", "\\vec{ΥϖB}", "\\lbrace\\rbrace",
    # \\left and \\right (0.6)
    "\\left", "\\left(", "\\left(x", "\\left(x\\right", "\\left(x\\right)", "\\left(x\\right]", "\\left[x\\right|",
    "\\left|x\\right|", "\\left (x\\right)", "\\left( x\\right)", "\\left(x\\right )", "\\left{x\\right}", "\\leftx",
    "\\left(x}", "{x\\right)", "\\right)", "x\\right)", "\\right)\\left(", "\\left(\\right)", "\\left(x\\right)^2",
    "\\left(x^2\\right)", "\\left(x_1\\right)", "\\left(\\frac{a}{b}\\right)", "\\left(\\frac{a}{b}\\right)^2",
    "\\left(\\binom{n}{k}\\right)", "\\left(\\sqrt{\\frac{a}{b}}\\right)", "\\left(\\overrightarrow{AB}\\right)",
    "\\frac{\\left(a\\right)}{b}", "\\frac{\\left(\\frac{a}{b}\\right)}{c}", "\\frac{1}{\\left(x\\right)^2}",
    "\\sqrt{\\left(\\frac{a}{b}\\right)}", "x^{\\left(a\\right)}", "\\hat{\\left(a\\right)}", "\\left(\\hat{a}\\right)",
    "\\left(\\left(x\\right)\\right)", "\\left(\\left(\\left(x\\right)\\right)\\right)",
    "\\left(\\left(\\left(\\left(x\\right)\\right)\\right)\\right)", "\\frac{a\\right)}{b}", "\\frac{\\left(a}{b\\right)}",
    "\\left(\\frac{1}{2}", "\\left(\\frac{1}{2}\\right", "\\left(" + "x" * 23 + "\\right)", "\\left(" + "x" * 24 + "\\right)",    # 30, 31
    "\\left(x\\right)\\left[y\\right]", "\\leftarrow\\left(x\\right)\\rightarrow", "\\left(\\vec{AB}\\right)",
    # \\mathbb, \\dfrac and \\tfrac (0.6)
    "\\mathbb{R}", "\\mathbb{R}^n", "x\\in\\mathbb{R}", "\\mathbb{E}[X]", "\\mathbb{A}", "\\mathbb{RR}", "\\mathbb{R",
    "\\mathbb R", "\\mathbb", "\\mathbbx{R}", "\\hat{\\mathbb{R}}", "\\vec{\\mathbb{R}\\mathbb{N}}", "x_{\\mathbb{N}}",
    "x^\\mathbb{Z}", "\\{\\mathbb{Q}\\}", "\\dfrac{a}{b}", "\\tfrac{1}{2}", "\\dfrac", "\\dfrac{a}", "\\dfracx{a}{b}",
    "\\dbinom{n}{k}", "\\tbinom{n}{2}", "\\int f\\,dx", "\\frac{a\\,b}{c\\;d}", "10\\,000", "\\hat{a\\,b}", "x^\\,",
    "\\vec{a\\,b}", "\\,", "\\:", "\\;", "\\!", "\\ ", "\\left(\\,x\\right)",
    "\\frac{\\dfrac{a}{b}}{\\tfrac{c}{d}}", "\\sqrt{\\tfrac{" + "x" * 12 + "}{2}}", "\\sqrt{\\tfrac{" + "x" * 13 + "}{2}}",    # 30, 31
]


# relaxed notation (relaxed.py) -----------------------------------------------

RELAXED_ATOMS = list("abcxyzn0123459+-=<>,.'|*") + ["12", "3.5", "2a", "<=", "->", "+-", "!=", "and", "km", "f"]


def relaxed_operand(rng, depth):
    r = rng.random()
    if depth < 3 and r < 0.3:
        return "(" + relaxed_formula(rng, depth + 1) + ")"
    if depth < 3 and r < 0.38:
        return "sqrt(" + relaxed_formula(rng, depth + 1) + ")"
    if r < 0.43:
        inner = rng.choice(["x", "y", "v", "z", "AB", "θ"]) if rng.random() < 0.7 or depth >= 3 else \
            relaxed_formula(rng, depth + 1)
        return rng.choice(list(L.ACCENTS)) + "(" + inner + ")"
    if r < 0.5:
        return rng.choice("fg") + "(" + relaxed_formula(rng, depth + 1) + ")" if depth < 3 else "x"
    return rng.choice(["a", "b", "x", "y", "n", "1", "2", "12", "3.5", "2a", "3x", "ab"])


def relaxed_formula(rng, depth=0):
    """A random expression in the relaxed notation, with words and slashes
    of the kinds prose has."""
    out = []
    for _ in range(rng.randint(1, 3 if depth else 6)):
        r = rng.random()
        if r < 0.2:
            out.append(relaxed_operand(rng, depth) + "/" + relaxed_operand(rng, depth))
        elif r < 0.35:
            s = relaxed_operand(rng, depth)
            for sc in rng.sample(["^", "_"], rng.randint(1, 2)):
                s += sc + (rng.choice(["2", "n", "i", "12", "-1", "x"]) if rng.random() < 0.6 or depth >= 3
                           else "(" + relaxed_formula(rng, depth + 1) + ")")
            out.append(s)
        elif r < 0.4:
            out.append(relaxed_operand(rng, depth))
        elif r < 0.47 and not depth:
            out.append(" ")
        else:
            out.append(rng.choice(RELAXED_ATOMS))
    return "".join(out)


def relaxed_mangle(rng, line):
    if not line:
        return line
    r, i = rng.random(), rng.randrange(len(line))
    if r < 0.25:
        return line[:i]
    if r < 0.45:
        return line[:i] + line[i + 1:]
    if r < 0.6:
        return line[:i] + line[i] + line[i:]
    if r < 0.75:
        return line[:i] + " " + line[i:]
    return line[:i] + rng.choice("()^_/") + line[i:]


def relaxed_lines(n, seed=1):
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        line = relaxed_formula(rng)
        for _ in range(rng.choice((0, 0, 1, 2))):
            line = relaxed_mangle(rng, line)
        out.append(line)
    return out


RELAXED_EDGES = [
    "", " ", "/", "//", "a/", "/b", "a//b", "1/2/3", "(", ")", "()", "()/()", "(a)/", "(a)/(", "(a)/(b",
    "x^", "x^(", "x^()", "x^^2", "x__1", "x^2^3", "x_1_2", "^2", "_1", "sqrt", "sqrt(", "sqrt()", "sqrt(x",
    "sqrtx", "asqrt(x)", "((((x))))", "(((((x)))))", "1/(1/(1/x))", "(1/(1/x))/2", "x^(y^(z^w))",
    "sqrt(sqrt(sqrt(x)))", "sqrt(sqrt(sqrt(sqrt(x))))", "(" + "a" * 30 + ")/b", "w/o", "and/or", "a/b",
    "a+b/c", "C/C++", "1_000", "x_1^2_3", "<=>", "=>", "<==", "x ->0", "(a + b)/2", "1/2 + 1/3",
    "hat", "hat(", "hat()", "hat(x", "hatx", "ahat(x)", "np.dot(x)", "x_dot(y)", "dot(a,b)", "dot(a, b)",
    "vec(AB)", "hat(12)", "hat(x y)", "bar(x_1)", "hat(hat(x))", "x^hat(y)", "hat(x)_1^2", "hat(x)^2/2",
    "vec(v)/(1+hat(x))", "hat(x)y", "tilde(f)(x)", "ddot(x) = -x", "((((hat(x))))", "(((((hat(x)))))",
    "dot(x)/ddot(x)",
    "vec(ABC)", "vec(AB)^2", "vec(AB)_1", "x_vec(AB)", "1/vec(AB)", "vec(AB)/vec(CD)", "sqrt(vec(PQ))",
    "vec(ab)+vec(bc)", "hat(vec(AB))", "vec(AB", "vec(" + "A" * 25 + ")", "vec(" + "A" * 26 + ")",    # 30, 31
    "(-b+-sqrt(b^2-4ac" + "x" * 6 + "))/(2a)", "(-b+-sqrt(b^2-4ac" + "x" * 7 + "))/(2a)",            # 30, 31
    "sqrt(" + "x" * 24 + ")", "sqrt(" + "x" * 25 + ")",                                             # 30, 31
]

# Formulas as people write them, in both notations, and nested ones, which
# take a shaper the most work: with the lines above, what the fonts' rules
# are ordered for (ruleorder.py).
COMMON = [
    "x=\\frac{-b}{2a}", "\\frac{a+b}{c+d}", "\\sqrt{x^2+y^2}", "\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}",
    "\\frac{1}{\\sqrt{2\\pi}} e^{-\\frac{z^2}{2}}", "\\int_0^1 x^2 dx = \\frac{1}{3}",
    "e^{i\\theta} = \\cos\\theta + i\\sin\\theta", "\\binom{n}{k} = \\frac{n!}{k!(n-k)!}",
    "\\lim_{x\\to 0} \\frac{\\sin x}{x} = 1", "\\vec{F} = m\\vec{a}", "\\hat{y} = \\beta_0 + \\beta_1 x",
    "a_{n+1} = a_n + d", "\\frac{d}{dx} x^n = n x^{n-1}", "x^2+2x+1=(x+1)^2", "\\left(\\frac{a}{b}\\right)^2",
    "\\frac{1}{2+\\frac{1}{x}}", "\\sqrt{\\frac{a}{b}}", "\\alpha^2 + \\beta^2 = \\gamma^2", "x \\in \\mathbb{R}",
    "\\frac{\\partial f}{\\partial x}", "\\bar{x} = \\frac{1}{n}\\sum x_i", "\\log_2 n", "\\overline{z} = a - bi",
    "|\\vec{v}| = \\sqrt{v_x^2+v_y^2}", "\\frac{x^2}{a^2} + \\frac{y^2}{b^2} = 1", "\\sqrt{\\sqrt{x}+\\sqrt{y}}",
    "\\frac{x_1}{\\sqrt{x_2}}", "\\frac{\\sqrt{a}}{\\sqrt{b}}", "\\sqrt{\\frac{1}{\\sqrt{x}}}",
    "\\left(\\frac{\\sqrt{x}}{y}\\right)", "\\binom{\\frac{a}{b}}{c}", "x^{\\frac{1}{n}}",
    "\\frac{\\hat{x}}{\\bar{y}}",
]
RELAXED_COMMON = [
    "y = ax^2 + bx + c", "x = -b/(2a)", "(x+1)/(x-1)", "1/(x+1) + 1/(x-1)", "c = sqrt(a^2+b^2)", "1/sqrt(2)",
    "sqrt(3)/2", "1/sqrt(2pi) e^(-z^2/2)", "a_n = a_1 r^(n-1)", "S_n = n(a_1+a_n)/2", "S = a/(1-r)",
    "(n(n+1)(2n+1))/6", "P = n!/(n-k)!", "log_2(x)", "e^x = 1 + x + x^2/2 + x^3/6",
    "tan(2x) = (2tan(x))/(1-tan(x)^2)", "F = (kq_1q_2)/r^2", "E = (1/2)kx^2", "E^2 = p^2c^2 + m^2c^4",
    "f_0 = 1/(2pi sqrt(LC))", "1/C = 1/C_1 + 1/C_2", "R = (R_1R_2)/(R_1+R_2)", "lambda = h/p",
    "s^2 = (x_1^2+x_2^2)/(n-1)", "t = (bar(x)-mu)/(s/sqrt(n))", "hat(p) = x/n", "hat(y) = b_0 + b_1x",
    "vec(u)+vec(v)", "vec(AB)/|vec(AB)|", "dot(x)^2/2", "x^(n+1)/(n+1)", "1/(1+x^2)", "(a+b)^2 = a^2 + 2ab + b^2",
    "(x+y)/2 >= sqrt(xy)", "1/2 + 1/4 + 1/8", "(1/2)/(3/4) = 2/3", "1/(2+1/(2+1/2))", "sqrt(2+sqrt(2))",
    "sqrt((a+b)/(c+d))", "km/h", "x^2/a^2 + y^2/b^2 = 1", "(x-h)^2 + (y-k)^2 = r^2", "x^(-1) = 1/x", "m/s^2",
    "a/(b+c/d)", "x_1, x_2, ..., x_n", "1/(a+1/(b+1/(c+d)))", "1/(2-1/(2-1/(2-x)))", "(1/x+1/y)/(1/x-1/y)",
    "((a+b)/c)/((d-e)/f)", "1/sqrt(a+1/sqrt(b))", "sqrt(1+1/sqrt(2))", "sqrt(sqrt(x)+sqrt(y))", "1/sqrt(sqrt(x)-1)",
    "sqrt(a/b)/sqrt(c/d)", "sqrt((1/a)/(1/b))", "(x^n/y^n)/(1/z)", "1/(sqrt(x)/(y/z))", "sqrt(x/sqrt(y/z))",
    "((1/a)/b)/(c/(1/d))", "x^(1/(n+1))/y^(1/n)", "1/(1/a+1/b+1/c)", "(vec(a)/b)/(vec(c)/d)",
    "(sqrt(x)+1)/(sqrt(x)-1)", "((x+1)/2)^2/((x-1)/2)^2", "bar(x)/sqrt(bar(y)/n)", "1/(x(1+1/x)(1-1/x))",
    "(sqrt(a/b)-1)/(sqrt(a/b)+1)", "sqrt(1/(1+1/n))", "a/(b/(c/(d/e)))", "(((a/b)/c)/d)/e",
]


def typical(relaxed=False, seed=501):
    """Lines to order the rules for: the edge cases, random lines (of a
    seed the tests don't use), and the formulas above, each as it is after
    every key. More random lines for the relaxed notation, whose font takes
    a shaper twice the work."""
    if relaxed:
        edges, common, rand = RELAXED_EDGES, RELAXED_COMMON, relaxed_lines(2000, seed)
    else:
        edges, common, rand = EDGES, COMMON, lines(500, seed)
    return [x for x in edges + rand + [x[:k] for x in common for k in range(1, len(x) + 1)] if x.strip()]
