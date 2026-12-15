*&---------------------------------------------------------------------*
*& Report ZALV_TABLE_DISPLAY
*&---------------------------------------------------------------------*
*& Zeigt den Inhalt einer beliebigen Datenbanktabelle als ALV-Liste an.
*& - Tabellenname, optionale WHERE-Bedingung und maximale Zeilenzahl
*&   auf dem Selektionsbild
*& - Filtern, Sortieren, Summieren, Export und Layouts über die
*&   Standard-Funktionen des ALV (CL_SALV_TABLE)
*& - Prüft, ob die Tabelle existiert und ob der Benutzer sie anzeigen darf
*&
*& Hinweis: Die WHERE-Bedingung wird direkt als dynamisches SQL
*& verwendet. Den Report daher nur für berechtigte Benutzer freigeben.
*&---------------------------------------------------------------------*
REPORT zalv_table_display.

SELECTION-SCREEN BEGIN OF BLOCK b1 WITH FRAME TITLE TEXT-001.
  PARAMETERS:
    p_tab   TYPE tabname OBLIGATORY,
    p_where TYPE c LENGTH 132 LOWER CASE,
    p_max   TYPE i DEFAULT 1000.
SELECTION-SCREEN END OF BLOCK b1.

*----------------------------------------------------------------------*
CLASS lcl_app DEFINITION FINAL.
  PUBLIC SECTION.
    METHODS run.

  PRIVATE SECTION.
    DATA mr_data TYPE REF TO data.

    METHODS table_ok
      RETURNING VALUE(rv_ok) TYPE abap_bool.
    METHODS read_data
      RETURNING VALUE(rv_ok) TYPE abap_bool.
    METHODS display.
ENDCLASS.

*----------------------------------------------------------------------*
CLASS lcl_app IMPLEMENTATION.

  METHOD run.
    IF table_ok( ) = abap_false.
      RETURN.
    ENDIF.
    IF read_data( ) = abap_false.
      RETURN.
    ENDIF.
    display( ).
  ENDMETHOD.

  METHOD table_ok.
    " Existiert die Tabelle (aktive Version) und ist sie lesbar?
    SELECT SINGLE tabclass FROM dd02l
      WHERE tabname  = @p_tab
        AND as4local = 'A'
      INTO @DATA(lv_tabclass).
    IF sy-subrc <> 0 OR lv_tabclass = 'INTTAB' OR lv_tabclass = 'APPEND'.
      MESSAGE |Tabelle { p_tab } gibt es nicht oder sie ist keine Datenbanktabelle.|
        TYPE 'S' DISPLAY LIKE 'E'.
      RETURN.
    ENDIF.

    " Darf der Benutzer die Tabelle anzeigen? (Berechtigungsobjekt S_TABU_DIS / S_TABU_NAM)
    CALL FUNCTION 'VIEW_AUTHORITY_CHECK'
      EXPORTING
        view_action = 'S'
        view_name   = p_tab
      EXCEPTIONS
        OTHERS      = 1.
    IF sy-subrc <> 0.
      MESSAGE |Keine Berechtigung, Tabelle { p_tab } anzuzeigen.| TYPE 'S' DISPLAY LIKE 'E'.
      RETURN.
    ENDIF.

    rv_ok = abap_true.
  ENDMETHOD.

  METHOD read_data.
    FIELD-SYMBOLS <lt_data> TYPE STANDARD TABLE.

    CREATE DATA mr_data TYPE STANDARD TABLE OF (p_tab).
    ASSIGN mr_data->* TO <lt_data>.

    TRY.
        " Eine leere WHERE-Bedingung liest alle Zeilen; p_max = 0 bedeutet: ohne Begrenzung
        SELECT * FROM (p_tab)
          WHERE (p_where)
          INTO TABLE @<lt_data>
          UP TO @p_max ROWS.
      CATCH cx_sy_dynamic_osql_error INTO DATA(lx_sql).
        MESSAGE lx_sql->get_text( ) TYPE 'S' DISPLAY LIKE 'E'.
        RETURN.
    ENDTRY.

    IF <lt_data> IS INITIAL.
      MESSAGE |Keine Einträge in { p_tab } gefunden.| TYPE 'S'.
      RETURN.
    ENDIF.

    rv_ok = abap_true.
  ENDMETHOD.

  METHOD display.
    FIELD-SYMBOLS <lt_data> TYPE STANDARD TABLE.
    ASSIGN mr_data->* TO <lt_data>.

    TRY.
        cl_salv_table=>factory(
          IMPORTING r_salv_table = DATA(lo_alv)
          CHANGING  t_table      = <lt_data> ).

        " Alle Standard-Funktionen: Filter, Sortierung, Summen, Export, Layouts …
        lo_alv->get_functions( )->set_all( abap_true ).
        lo_alv->get_columns( )->set_optimize( abap_true ).

        DATA(lo_display) = lo_alv->get_display_settings( ).
        lo_display->set_striped_pattern( abap_true ).
        lo_display->set_list_header( |{ p_tab }: { lines( <lt_data> ) } Einträge| ).

        " Layouts (inkl. gespeicherter Filter) speichern erlauben
        DATA(lo_layout) = lo_alv->get_layout( ).
        lo_layout->set_key( VALUE #( report = sy-repid ) ).
        lo_layout->set_save_restriction( if_salv_c_layout=>restrict_none ).

        lo_alv->display( ).
      CATCH cx_salv_msg INTO DATA(lx_salv).
        MESSAGE lx_salv->get_text( ) TYPE 'S' DISPLAY LIKE 'E'.
    ENDTRY.
  ENDMETHOD.

ENDCLASS.

*----------------------------------------------------------------------*
START-OF-SELECTION.
  NEW lcl_app( )->run( ).
