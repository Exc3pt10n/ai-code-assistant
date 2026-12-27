sap.ui.define([
  "sap/ui/core/mvc/Controller",
  "sap/m/Toast",
  "sap/ui/model/Filter",
  "sap/ui/model/FilterOperator"
], function (Controller, Toast, Filter, FilterOperator) {
  "use strict";
  return Controller.extend("demo.kunden.controller.Kunden", {
    onSuche: function (oEvent) {
      var sText = oEvent.getParameter("value");
      var aFilter = sText ? [new Filter("name", FilterOperator.Includes, sText)] : [];
      this.byId("tabelle").getBinding("items").filter(aFilter);
    },

    onSpeichern: function () {
      Toast.show("Gespeichert");
    }
  });
});
