#include <QApplication>
#include <QFile>
#include <QJsonDocument>
#include <QPixmap>
#include <QUrl>
#include <QtWebKitWidgets/QWebFrame>
#include <QtWebKitWidgets/QWebView>
#include <cstdio>
#include <cstring>
#include <unistd.h>

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (argc != 3 && argc != 4) {
        std::fprintf(stderr, "usage: %s PAGE_HTML OUTPUT_PNG|--window [SNAPSHOT_JSON]\n", argv[0]);
        return 2;
    }
    const bool interactive = std::strcmp(argv[2], "--window") == 0;

    QWebView view;
    view.setWindowTitle(QString::fromLatin1("A90 Technical Dials - ARM QtWebKit (QEMU)"));
    view.setFixedSize(1280, 480);
    view.show();
    view.load(QUrl::fromLocalFile(QString::fromUtf8(argv[1])));
    QWebFrame *frame = view.page()->mainFrame();
    bool ready = false;
    for (int attempt = 0; attempt < 200; ++attempt) {
        app.processEvents();
        if (frame->evaluateJavaScript(QString::fromLatin1(
                "typeof window.a90PerformancePage === 'object'")).toBool()) {
            ready = true;
            break;
        }
        usleep(50000);
    }
    if (!ready) {
        std::fprintf(stderr, "Technical Dials page did not load: %s\n", argv[1]);
        return 3;
    }

    if (argc == 4) {
        QFile input(QString::fromUtf8(argv[3]));
        if (!input.open(QIODevice::ReadOnly)) {
            std::fprintf(stderr, "cannot read snapshot: %s\n", argv[3]);
            return 4;
        }
        const QJsonDocument snapshot = QJsonDocument::fromJson(input.readAll());
        if (!snapshot.isObject()) {
            std::fprintf(stderr, "expected a JSON snapshot object: %s\n", argv[3]);
            return 4;
        }
        frame->evaluateJavaScript(QString::fromUtf8(QByteArray("window.a90PerformancePage.render(") +
            snapshot.toJson(QJsonDocument::Compact) + ")"));
    }
    app.processEvents();
    const auto readings = frame->evaluateJavaScript(QString::fromLatin1(
        "['oil-pressure','boost-pressure','engine-torque'].map(function (id) {"
        "return document.getElementById(id).textContent;}).join(', ')")).toString().toUtf8();
    std::printf("Qt %s | %s\n", qVersion(), readings.constData());
    std::fflush(stdout);
    if (interactive)
        return app.exec();

    const QPixmap image = view.grab();
    if (image.width() != 1280 || image.height() != 480 ||
        !image.save(QString::fromUtf8(argv[2]), "PNG")) {
        std::fprintf(stderr, "cannot save 1280x480 image: %s\n", argv[2]);
        return 5;
    }
    return 0;
}
