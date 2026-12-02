// Plain test window for the inactive transparency tests.
// usage: client <title> <app id>
// IO_COLOR_FILE=<path>: paints black while that file contains "black", else white
// (checked every 50 ms), so a test can solve for opacity independent of what's behind.
#include <QFile>
#include <QGuiApplication>
#include <QPainter>
#include <QRasterWindow>
#include <QTimer>
class W : public QRasterWindow {
public:
    QColor colour = Qt::white;
protected:
    void paintEvent(QPaintEvent *) override { QPainter p(this); p.fillRect(QRect(QPoint(0, 0), size()), colour); }
};
int main(int argc, char **argv) {
    QGuiApplication::setDesktopFileName(QString::fromLocal8Bit(argc > 2 ? argv[2] : "iotest"));
    QGuiApplication app(argc, argv);
    W w; w.setTitle(QString::fromLocal8Bit(argc > 1 ? argv[1] : "io")); w.resize(360, 260); w.show();
    const QString file = qEnvironmentVariable("IO_COLOR_FILE");
    QTimer t;
    if (!file.isEmpty()) {
        QObject::connect(&t, &QTimer::timeout, [&] {
            QFile f(file);
            const QColor want = f.open(QIODevice::ReadOnly) && f.readAll().trimmed() == "black" ? Qt::black : Qt::white;
            if (want != w.colour) { w.colour = want; w.update(); }
        });
        t.start(50);
    }
    return app.exec();
}
