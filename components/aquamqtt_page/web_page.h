#pragma once

#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/component.h"

namespace esphome::aquamqtt_page {

/// Answers the request of the page itself, everything else is done by web_server.
class WebPage final : public Component, public AsyncWebHandler {
 public:
  WebPage(web_server_base::WebServerBase *base, const uint8_t *content, size_t size)
      : base_(base), content_(content), size_(size) {}

  void setup() override {
    this->base_->init();
    this->base_->add_handler(this);
  }
  /// The first handler wins: after the captive portal (WIFI + 1, WIFI) and before web_server (WIFI - 1).
  float get_setup_priority() const override { return setup_priority::WIFI - 0.5f; }

  bool canHandle(AsyncWebServerRequest *request) const override {
    if (request->method() != HTTP_GET)
      return false;
    char url[AsyncWebServerRequest::URL_BUF_SIZE];
    return request->url_to(url) == "/";
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    AsyncWebServerResponse *response = request->beginResponse(200, "text/html", this->content_, this->size_);
    response->addHeader("Content-Encoding", "gzip");
    request->send(response);
  }

 protected:
  web_server_base::WebServerBase *base_;
  const uint8_t *content_;
  size_t size_;
};

}  // namespace esphome::aquamqtt_page
