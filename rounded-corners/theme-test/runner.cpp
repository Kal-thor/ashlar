#include <QApplication>
#include <QLibrary>
#include <QDebug>
int main(int argc, char **argv) {
    QApplication app(argc,argv);
    QLibrary lib(argv[1]);
    auto run = reinterpret_cast<int(*)()>(lib.resolve("runTests"));
    if (!run) { qCritical() << lib.errorString(); return 2; }
    return run();
}
