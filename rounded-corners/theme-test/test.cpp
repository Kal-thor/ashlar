#include "WindowConfig.h"
#include "Config.h"
#include <QApplication>
#include <QPalette>
#include <KConfigGroup>
#include <QDebug>
#include <stdexcept>
using namespace ShapeCorners;
static void require(bool ok, const char *msg) { if(!ok) throw std::runtime_error(msg); qInfo() << "PASS" << msg; }
static QColor rgb(FloatColor c) { return QColor(qRound(c.r),qRound(c.g),qRound(c.b),qRound(c.a)); }
extern "C" int runTests() {
 try {
    auto config=Config::self(); KConfigGroup g(config->config(),"Round-Corners");
    g.writeEntry("ActiveOutlineUsePalette",true);
    g.writeEntry("ActiveOutlinePalette",12);
    g.writeEntry("ActiveOutlineAlpha",238);
    g.writeEntry("ActiveOutlineColor2UsePalette",true);
    g.writeEntry("ActiveOutlinePalette2",0);
    g.writeEntry("OutlineIsGradient",true);
    g.writeEntry("OutlineColor2",QColor("red")); g.sync(); config->load();
    QPalette p=qApp->palette(); p.setColor(QPalette::Highlight,QColor(30,100,200)); p.setColor(QPalette::WindowText,QColor(230,220,210));
    qApp->setPalette(p); qApp->processEvents();
    auto a=WindowConfig::activeWindowConfig().outline;
    require(rgb(a.color1)==QColor(30,100,200,238),"first colour comes from theme accent");
    require(rgb(a.color2)==QColor(230,220,210,238),"second colour comes from theme text with matching opacity");
    p.setColor(QPalette::Highlight,QColor(60,70,80)); p.setColor(QPalette::WindowText,QColor(150,160,170));
    qApp->setPalette(p); qApp->processEvents(); a=WindowConfig::activeWindowConfig().outline;
    require(rgb(a.color1)==QColor(60,70,80,238) && rgb(a.color2)==QColor(150,160,170,238),"both colours update after theme palette changes");
    g.writeEntry("ActiveOutlinePalette2",14); g.sync(); config->load();
    p.setColor(QPalette::Link,QColor(10,90,240)); qApp->setPalette(p); qApp->processEvents();
    a=WindowConfig::activeWindowConfig().outline;
    require(rgb(a.color2)==QColor(10,90,240,238),"Link selection resolves the actual palette link role");
    g.writeEntry("OutlineIsGradient",false); g.sync(); config->load(); a=WindowConfig::activeWindowConfig().outline;
    require(rgb(a.color1)==rgb(a.color2),"one-colour mode is solid");
    g.writeEntry("OutlineIsGradient",true); g.writeEntry("ActiveOutlineColor2UsePalette",false); g.sync(); config->load(); a=WindowConfig::activeWindowConfig().outline;
    require(rgb(a.color2)==QColor("red"),"custom presets retain their fixed second colour");
    return 0;
 } catch(const std::exception &e) { qCritical()<<e.what(); return 1; }
}
