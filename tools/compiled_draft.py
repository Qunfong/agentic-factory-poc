"""Judge a drafted scenario by the class files javac made of it, never by running it.

Every package a class reaches is named in its constant pool or its annotations, however the source spells it.
"""
import dataclasses, pathlib, re, struct

ALLOWED_CLASS = re.compile(r"""
    java/net/(URI|URISyntaxException|URLEncoder|URLDecoder|http/[\w$]+)
  | java/util/(?!(logging|zip|jar|prefs|spi)/|(ServiceLoader|Formatter)(\$|$))[\w/$]+
  | java/(time|math)/[\w/$]+
  | java/lang/(?!(Runtime|Process|ProcessBuilder|ProcessHandle|ClassLoader|Module|ModuleLayer|StackWalker
                 |SecurityManager|Compiler)(\$|$))[\w$]+
  | java/lang/invoke/(MethodHandles(\$Lookup)?|MethodHandle|MethodType|CallSite|TypeDescriptor(\$\w+)?
                      |LambdaMetafactory|StringConcatFactory)
  | java/lang/runtime/(ObjectMethods|SwitchBootstraps)
  | org/junit/jupiter/(api|params)/[\w/$]+
""", re.X)
NAMED_IN_DESCRIPTOR = re.compile(r"L((?:[\w$]+/)+[\w$]+)[;<]")
ONLY_MEMBERS = {"java/lang/System": {"getProperty"},
                "java/lang/Class": {"getName", "getSimpleName", "desiredAssertionStatus"}}
BOOTSTRAPS = {"java/lang/invoke/LambdaMetafactory", "java/lang/invoke/StringConcatFactory"}
PROXY_OVERRIDES = {"proxy", "NO_PROXY"}
JUPITER = "Lorg/junit/jupiter/"
TAG, TAGS, NESTED = f"{JUPITER}api/Tag;", f"{JUPITER}api/Tags;", f"{JUPITER}api/Nested;"
VOID_TESTS = {f"{JUPITER}api/Test;", f"{JUPITER}api/RepeatedTest;", f"{JUPITER}params/ParameterizedTest;"}
RETURNING_TESTS = {f"{JUPITER}api/TestFactory;", f"{JUPITER}api/TestTemplate;"}
PRIVATE, STATIC, ABSTRACT = 0x0002, 0x0008, 0x0400
UTF8, CLASS, NAME_AND_TYPE, MEMBER_REFS = 1, 7, 12, (9, 10, 11)
TWO_SLOTS = (5, 6)
SIZES = {3: 4, 4: 4, 5: 8, 6: 8, 7: 2, 8: 2, 9: 4, 10: 4, 11: 4, 12: 4, 15: 3, 16: 2, 17: 4, 18: 4, 19: 2, 20: 2}


@dataclasses.dataclass
class Method:
    access: int
    descriptor: str
    annotations: list


@dataclasses.dataclass
class Compiled:
    name: str
    access: int
    references: set
    members: set
    annotations: list
    methods: list


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, size):
        chunk = self.data[self.at:self.at + size]
        if len(chunk) != size:
            raise ValueError("truncated class file")
        self.at += size
        return chunk

    def u1(self):
        return self.take(1)[0]

    def u2(self):
        return struct.unpack(">H", self.take(2))[0]

    def u4(self):
        return struct.unpack(">I", self.take(4))[0]


def constant_pool(reader):
    pool, count, index = {}, reader.u2(), 1
    while index < count:
        tag = reader.u1()
        if tag == UTF8:
            pool[index] = (tag, reader.take(reader.u2()).decode("utf-8", "replace"))
        else:
            pool[index] = (tag, reader.take(SIZES[tag]))
        index += 2 if tag in TWO_SLOTS else 1
    return pool


def pair(raw):
    return struct.unpack(">HH", raw)


def class_at(pool, index):
    return pool[struct.unpack(">H", pool[index][1])[0]][1]


def attributes(reader, pool):
    found = {}
    for _ in range(reader.u2()):
        name = pool[reader.u2()][1]
        found[name] = reader.take(reader.u4())
    return found


def element_value(reader, pool):
    tag = chr(reader.u1())
    if tag == "s":
        return pool[reader.u2()][1]
    if tag == "@":
        return annotation(reader, pool)
    if tag == "[":
        return [element_value(reader, pool) for _ in range(reader.u2())]
    reader.take(4 if tag == "e" else 2)
    return None


def annotation(reader, pool):
    kind = pool[reader.u2()][1]
    return kind, {pool[reader.u2()][1]: element_value(reader, pool) for _ in range(reader.u2())}


def annotations(found, pool):
    raw = found.get("RuntimeVisibleAnnotations")
    if not raw:
        return []
    reader = Reader(raw)
    return [annotation(reader, pool) for _ in range(reader.u2())]


def member(reader, pool):
    access = reader.u2()
    reader.u2()
    descriptor = pool[reader.u2()][1]
    return Method(access, descriptor, annotations(attributes(reader, pool), pool))


def declared_access(access, name, found, pool):
    reader = Reader(found.get("InnerClasses", b"\0\0"))
    for _ in range(reader.u2()):
        inner, _, _, flags = reader.u2(), reader.u2(), reader.u2(), reader.u2()
        if class_at(pool, inner) == name:
            return access | flags
    return access


def references_in(pool):
    found = set()
    for tag, value in pool.values():
        if tag == UTF8:
            found.update(NAMED_IN_DESCRIPTOR.findall(value))
        elif tag == CLASS:
            name = pool[struct.unpack(">H", value)[0]][1]
            if not name.startswith("["):
                found.add(name)
    return found


def members_in(pool):
    refs = (pair(value) for tag, value in pool.values() if tag in MEMBER_REFS)
    return {(class_at(pool, owner), pool[pair(pool[named][1])[0]][1]) for owner, named in refs}


def parse(data):
    reader = Reader(data)
    reader.take(8)
    pool = constant_pool(reader)
    access, this = reader.u2(), reader.u2()
    reader.u2()
    reader.take(2 * reader.u2())
    for _ in range(reader.u2()):
        member(reader, pool)
    methods = [member(reader, pool) for _ in range(reader.u2())]
    found = attributes(reader, pool)
    name = class_at(pool, this)
    return Compiled(name, declared_access(access, name, found, pool), references_in(pool), members_in(pool),
                    annotations(found, pool), methods)


def allowed_member(owner, name):
    if name in PROXY_OVERRIDES:
        return False
    if owner.startswith("java/lang/invoke/"):
        return owner in BOOTSTRAPS
    return name in ONLY_MEMBERS.get(owner, {name})


def reach_problems(classes):
    own = {c.name for c in classes}
    references = set().union(*(c.references for c in classes)) - own
    members = set().union(*(c.members for c in classes))
    return ([f"reference not allowed: {name}" for name in sorted(references) if not ALLOWED_CLASS.fullmatch(name)]
            + [f"member not allowed: {owner}.{name}" for owner, name in sorted(members)
               if not allowed_member(owner, name)])


def tags_of(found):
    direct = [values["value"] for kind, values in found if kind == TAG]
    repeated = [values["value"] for kind, container in found if kind == TAGS for _, values in container["value"]]
    return set(direct + repeated)


def is_run_by_junit(method):
    kinds = {kind for kind, _ in method.annotations}
    if method.access & (PRIVATE | STATIC | ABSTRACT):
        return False
    return bool(kinds & RETURNING_TESTS) or bool(kinds & VOID_TESTS) and method.descriptor.endswith(")V")


def is_test_class(compiled, main, by_name):
    if compiled.access & ABSTRACT:
        return False
    if compiled.name == main:
        return True
    outer = by_name.get(compiled.name.rpartition("$")[0])
    nested = any(kind == NESTED for kind, _ in compiled.annotations)
    return bool(outer) and nested and not compiled.access & STATIC and is_test_class(outer, main, by_name)


def tag_problems(classes, main, ids):
    by_name = {c.name: c for c in classes}
    methods = [m for c in classes for m in c.methods]
    everywhere = set().union(*(tags_of(x.annotations) for x in classes + methods))
    tested = set().union(*(tags_of(m.annotations) for c in classes if is_test_class(c, main, by_name)
                           for m in c.methods if is_run_by_junit(m)))
    return ([f"no test tagged {i}" for i in ids if i not in tested]
            + [f"tag {t} is not a criterion of this issue" for t in sorted(everywhere - set(ids))])


def problems(classes_dir, class_name, ids):
    classes = [parse(f.read_bytes()) for f in sorted(pathlib.Path(classes_dir).rglob("*.class"))]
    main = class_name.replace(".", "/")
    package = main.rpartition("/")[0] + "/"
    if main not in {c.name for c in classes}:
        return [f"compiling gave no class {class_name}"]
    return ([f"class outside the scenario package: {c.name}" for c in classes if not c.name.startswith(package)]
            + reach_problems(classes) + tag_problems(classes, main, ids))
