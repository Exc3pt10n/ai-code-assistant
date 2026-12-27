REPORT zbestand_alv.

TYPES: BEGIN OF ty_bestand,
         material TYPE c LENGTH 18,
         werk     TYPE c LENGTH 4,
         menge    TYPE p LENGTH 13 DECIMALS 3,
       END OF ty_bestand.

CLASS lcl_bestand DEFINITION FINAL.
  PUBLIC SECTION.
    METHODS zeige.
  PRIVATE SECTION.
    DATA mt_bestand TYPE STANDARD TABLE OF ty_bestand WITH DEFAULT KEY.
    METHODS bei_doppelklick FOR EVENT double_click OF cl_salv_events_table
      IMPORTING row column.
ENDCLASS.

CLASS lcl_bestand IMPLEMENTATION.
  METHOD zeige.
    DATA lo_alv     TYPE REF TO cl_salv_table.
    DATA lo_spalte  TYPE REF TO cl_salv_column_table.

    mt_bestand = VALUE #( ( material = 'SCHRAUBE-M8' werk = '1000' menge = '1200' )
                          ( material = 'MUTTER-M8'   werk = '1000' menge = '950' ) ).
    TRY.
        cl_salv_table=>factory(
          EXPORTING r_salv_table = lo_alv
          CHANGING  t_table      = mt_bestand ).

        " Symbolleiste mit allen Funktionen
        lo_alv->get_functions( )->set_all_functions( abap_true ).

        " Streifenmuster und Überschrift
        DATA(lo_anzeige) = lo_alv->get_display_settings( ).
        lo_anzeige->set_zebra( abap_true ).
        lo_anzeige->set_title( 'Bestand je Werk' ).

        " MATERIAL ist Schlüsselspalte
        DATA(lo_spalten) = lo_alv->get_columns( ).
        lo_spalten->get_column( 'MATERIAL' )->set_key( abap_true ).

        " Eigene Überschrift für MENGE
        lo_spalte ?= lo_spalten->get_column( 'MENGE' ).
        lo_spalte->set_column_text( 'Freier Bestand' ).

        " Größte Menge zuerst
        lo_alv->get_sorts( )->add_sort( column = 'MENGE' descending = abap_true ).

        " Doppelklick zeigt das Material
        SET HANDLER bei_doppelklick FOR lo_alv->get_event( ).

        lo_alv->display( ).
      CATCH cx_salv_message INTO DATA(lx_fehler).
        MESSAGE lx_fehler->get_text( ) TYPE 'I'.
    ENDTRY.
  ENDMETHOD.

  METHOD bei_doppelklick.
    READ TABLE mt_bestand INDEX row INTO DATA(ls_bestand).
    IF sy-subrc = 0.
      MESSAGE ls_bestand-material TYPE 'S'.
    ENDIF.
  ENDMETHOD.
ENDCLASS.

START-OF-SELECTION.
  NEW lcl_bestand( )->zeige( ).
